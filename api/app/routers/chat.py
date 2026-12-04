import logging
import time

from fastapi import APIRouter, HTTPException
from langchain_core.messages import HumanMessage

from app.agent.builder import get_graph
from app.agent.utils import clean_text, text_of, tools_used_this_turn
from app.config import settings
from app.db.models import Store
from app.db.session import SessionLocal
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.cache import check_rate_limit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    # 1. Rate limit — первым: спам не должен тратить токены
    rl_key = f"ratelimit:{req.store_id}:{req.channel}:{req.external_user_id}"
    if not check_rate_limit(rl_key, settings.chat_rate_limit):
        raise HTTPException(status_code=429, detail="Too many messages, please wait a minute")

    # 2. Магазин существует?
    with SessionLocal() as db:
        if db.get(Store, req.store_id) is None:
            raise HTTPException(status_code=404, detail="Store not found")

    message = clean_text(req.message)
    if not message:
        raise HTTPException(status_code=422, detail="Empty message")

    thread_id = f"{req.store_id}:{req.channel}:{req.external_user_id}"
    config = {
        "configurable": {"thread_id": thread_id},
        "run_name": "chat_turn",
        "metadata": {"store_id": req.store_id, "channel": req.channel},
        "recursion_limit": 25,
    }

    # 3. Граф
    start = time.perf_counter()
    try:
        result = get_graph().invoke(
            {"messages": [HumanMessage(content=message)], "store_id": req.store_id}, config=config
        )
    except Exception:
        logger.exception("chat failed for thread %s", thread_id)  # подробности — только в логи
        raise HTTPException(status_code=503, detail="Assistant is temporarily unavailable")

    return ChatResponse(
        reply=text_of(result["messages"][-1]),
        language=result.get("language", "az"),
        intent=result.get("intent", "smalltalk"),
        tools_used=tools_used_this_turn(result["messages"]),
        thread_id=thread_id,
        latency_ms=int((time.perf_counter() - start) * 1000),
    )