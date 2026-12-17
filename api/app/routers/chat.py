import logging
import time
import html
from app.services.channels import render, reply_format
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from langchain_core.messages import HumanMessage

from app.agent.builder import get_graph
from app.agent.utils import clean_text, text_of, tools_used_this_turn
from app.config import settings
from app.db.models import Store
from app.db.session import SessionLocal
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.cache import check_rate_limit
from app.services.conversations import get_or_create, graph_config, hours_since
from app.services.customers import get_or_create_customer, remember_preferences
from app.services.notify import notify_customer_message, notify_handoff
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])

COMMANDS = {"/start", "/help"}
GREETING = (
    "Salam! Mən <b>{store}</b> mağazasının virtual məsləhətçisiyəm 🌸\n"
    "Ətir seçməyə, qiymət və çatdırılma barədə məlumat verməyə, sifariş rəsmiləşdirməyə kömək edərəm. "
    "Sadəcə nə axtardığınızı yazın.\n\n"
    "Здравствуйте! Я виртуальный консультант магазина <b>{store}</b>. "
    "Помогу выбрать аромат, подскажу цены и доставку, оформлю заказ. Просто напишите, что ищете."
)


def is_command(message: str) -> bool:
    """'/start', '/start ref123', '/start@SatisBot' -> True"""
    first = message.split()[0].split("@")[0].lower()
    return first in COMMANDS

@router.post("", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    rl_key = f"ratelimit:{req.store_id}:{req.channel}:{req.external_user_id}"
    if not check_rate_limit(rl_key, settings.chat_rate_limit):
        raise HTTPException(status_code=429, detail="Too many messages, please wait a minute")

    message = clean_text(req.message)
    if not message:
        raise HTTPException(status_code=422, detail="Empty message")

    with SessionLocal() as db:
        store = db.get(Store, req.store_id)                        # 🆕 сохраняем магазин в переменную
        if store is None:                                          # 🆕 было: if db.get(Store, req.store_id) is None:
            raise HTTPException(status_code=404, detail="Store not found")

        conv = get_or_create(db, req.store_id, req.channel, req.external_user_id)
        now = datetime.now(timezone.utc)
        gap_hours = hours_since(conv.last_message_at, now)  # 🆕 до обновления времени
        conv.last_message_at = now
        conv.last_inbound_at = now
        db.commit()  # диалог должен быть виден инструментам; не держим транзакцию во время LLM

        # Диалог у оператора: бот молчит, сообщение копится для оператора, токены не тратятся
        if conv.status != "bot":
            conv.pending_messages = [*conv.pending_messages, message]
            db.commit()
            notify_customer_message(store, conv, message)          # 🆕 оповещение «💬 новое сообщение»
            return ChatResponse(reply="", language=None, intent="handoff", tools_used=[],
                                thread_id=conv.thread_id, latency_ms=0, status=conv.status)

        if is_command(message):  # мгновенный ответ без LLM и без записи в историю графа
            greeting = GREETING.format(store=html.escape(store.name))
            return ChatResponse(
                reply=greeting if req.channel == "telegram" else greeting.replace("<b>", "**").replace("</b>", "**"),
                reply_format=reply_format(req.channel),
                language=None, intent="command", tools_used=[],
                thread_id=conv.thread_id, latency_ms=0, status=conv.status,
            )

        config = graph_config(conv)
        start = time.perf_counter()
        try:
            result = get_graph().invoke(
                {"messages": [HumanMessage(content=message)], "store_id": req.store_id,
                 "gap_hours": round(gap_hours, 1)},
                config=config,
            )
        except Exception:
            logger.exception("chat failed for thread %s", conv.thread_id)
            raise HTTPException(status_code=503, detail="Assistant is temporarily unavailable")

        if get_graph().get_state(config).interrupts:
            conv.status = "waiting_operator"
            conv.handoff_reason = result.get("handoff_reason")
            notify_handoff(store, conv, conv.handoff_reason, message)   # 🆕 оповещение «🔴 ждёт оператора»

        if result.get("intent") == "product":
            customer = get_or_create_customer(db, conv)
            remember_preferences(customer, result.get("filters") or {}, result.get("search_query_ru"))

        db.commit()
        return ChatResponse(
            reply=render(text_of(result["messages"][-1]), req.channel),
            reply_format=reply_format(req.channel),
            language=result.get("language"),
            intent=result.get("intent"),
            tools_used=tools_used_this_turn(result["messages"]),
            thread_id=conv.thread_id,
            latency_ms=int((time.perf_counter() - start) * 1000),
            status=conv.status,
        )