from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.builder import get_graph
from app.agent.utils import clean_text, text_of
from app.db.models import Conversation
from app.db.session import SessionLocal
from app.services.conversations import graph_config
from app.services.notify import notify_customer

router = APIRouter(prefix="/handoffs", tags=["operator"])


class OperatorReply(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ReleaseRequest(BaseModel):
    text: str | None = Field(None, max_length=2000)


def conversation_info(c: Conversation) -> dict:
    return {
        "id": c.id, "thread_id": c.thread_id, "channel": c.channel,
        "external_user_id": c.external_user_id, "status": c.status,
        "handoff_reason": c.handoff_reason, "pending_messages": c.pending_messages,
        "last_message_at": c.last_message_at,
    }


@router.get("")
def list_handoffs(store_id: int) -> list[dict]:
    """Очередь оператора: сначала те, кто ещё ждёт первого ответа."""
    with SessionLocal() as db:
        convs = db.scalars(select(Conversation).where(
            Conversation.store_id == store_id, Conversation.status != "bot")).all()
        convs = sorted(convs, key=lambda c: (c.status != "waiting_operator", c.last_message_at))
        return [conversation_info(c) for c in convs]


@router.get("/{conversation_id}/messages")
def history(conversation_id: int) -> dict:
    with SessionLocal() as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        info, config = conversation_info(conv), graph_config(conv)

    messages = []
    for m in get_graph().get_state(config).values.get("messages", []):
        if isinstance(m, HumanMessage):
            role = "customer"
        elif isinstance(m, AIMessage):
            role = "operator" if m.name == "operator" else "bot"
        else:
            continue  # результаты tools оператору не нужны
        text = text_of(m)
        if text:  # пропускаем ответы бота, где были только вызовы tools
            messages.append({"role": role, "text": text})
    return {"conversation": info, "messages": messages}


def resume(conversation_id: int, action: str, text: str | None) -> dict:
    with SessionLocal() as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conv.status == "bot":
            raise HTTPException(status_code=409, detail="Conversation is not with an operator")

        decision = {"action": action, "text": text, "customer_messages": conv.pending_messages}
        get_graph().invoke(Command(resume=decision), config=graph_config(conv, run_name="operator_" + action))

        conv.pending_messages = []
        conv.status = "bot" if action == "release" else "operator"
        conv.last_message_at = datetime.now(timezone.utc)
        db.commit()
        if decision.get("text"):
            notify_customer(conv, decision["text"])
        # delivered_text на Дне 5 n8n отправит покупателю в Telegram
        return {"conversation_id": conv.id, "status": conv.status, "channel": conv.channel,
                "external_user_id": conv.external_user_id, "delivered_text": text}


@router.post("/{conversation_id}/reply")
def reply(conversation_id: int, body: OperatorReply) -> dict:
    return resume(conversation_id, "reply", clean_text(body.text))


@router.post("/{conversation_id}/release")
def release(conversation_id: int, body: ReleaseRequest) -> dict:
    return resume(conversation_id, "release", clean_text(body.text) if body.text else None)