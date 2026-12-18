"""События для людей: оповещения операторам и доставка ответов оператора покупателю.

API решает, КОМУ и ЧТО отправить, и готовит текст. n8n только доставляет его в канал.
Уведомления уходят в фоне: если n8n лежит, покупатель всё равно получает ответ бота.
"""
import html
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.config import settings
from app.db.models import Conversation, Order, Store
from app.services.channels import render

logger = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notify")

DELIVERY = {"pickup": "самовывоз", "courier": "курьер"}


def esc(value) -> str:
    """Всё, что пришло от покупателя или модели, экранируем ДО вставки в HTML."""
    return html.escape(str(value or ""), quote=False)


def _post(event: dict) -> None:
    try:
        r = httpx.post(
            settings.n8n_events_url,
            json=event,
            headers={"X-SatisBot-Secret": settings.events_secret},
            timeout=5,
        )
        r.raise_for_status()
    except Exception:
        logger.exception("notify failed: type=%s", event.get("type"))


def _send(kind: str, channel: str, chat_id: str, text: str) -> None:
    """Поставить отправку в очередь и сразу вернуться (fire-and-forget)."""
    if not settings.n8n_events_url or not settings.events_secret:
        logger.warning("notify disabled: N8N_EVENTS_URL / EVENTS_SECRET not set")
        return
    event = {"type": kind, "channel": channel, "chat_id": str(chat_id), "text": text, "parse_mode": "HTML"}
    _pool.submit(_post, event)


def _to_operators(store: Store, kind: str, text: str) -> None:
    if not store.operator_chat_id:
        logger.warning("store %s has no operator_chat_id, skip %s", store.id, kind)
        return
    _send(kind, "telegram", store.operator_chat_id, text)


def is_test(conv: Conversation) -> bool:
    """Канал cli — наши тесты и eval: операторов о нём не беспокоим."""
    return conv.channel == "cli"


def who(conv: Conversation) -> str:
    return f"{esc(conv.channel)}:{esc(conv.external_user_id)}"


# ---------- операторам ----------

def notify_handoff(store: Store, conv: Conversation, reason: str | None, last_message: str) -> None:
    if is_test(conv):
        return
    # reason и last_message пришли от модели/покупателя -> экранируем; who() уже экранирует сам
    text = (
        f"🔴 <b>Диалог №{conv.id} ждёт оператора</b>\n"
        f"Покупатель: {who(conv)}\n"
        f"Причина: {esc(reason or '—')}\n"
        f"Сообщение: «{esc(last_message[:300])}»"
    )
    _to_operators(store, "handoff", text)


def notify_customer_message(store: Store, conv: Conversation, message: str) -> None:
    if is_test(conv):
        return
    text = (
        f"💬 <b>Новое сообщение</b> в диалоге №{conv.id} ({who(conv)}):\n"
        f"«{esc(message[:300])}»"
    )
    _to_operators(store, "customer_message", text)


def notify_new_order(store: Store, conv: Conversation, order: Order, title: str) -> None:
    if is_test(conv):
        return
    price = float(order.price_azn) if order.price_azn is not None else None
    if price is None:
        total = "цена не указана"
    else:
        items = round(price * order.quantity, 2)
        if order.delivery_fee is not None:
            fee = float(order.delivery_fee)
            total = f"{round(items + fee, 2)} AZN (доставка {'бесплатно' if fee == 0 else f'{fee} AZN'})"
        else:
            total = f"{items} AZN + доставка в регион (уточнить)"
    delivery = DELIVERY.get(order.delivery, order.delivery)
    if order.address:
        delivery += f": {esc(order.address)}"
    text = (
        f"🆕 <b>Заказ №{order.id}</b>\n"
        f"{esc(title)} × {order.quantity} = <b>{total}</b>\n"
        f"👤 {esc(order.customer_name)} · 📞 {esc(order.phone)}\n"
        f"🚚 {delivery}\n"
        f"Диалог: {who(conv)}"
    )
    _to_operators(store, "new_order", text)


# ---------- покупателю ----------

def notify_customer(conv: Conversation, text: str) -> None:
    """Ответ оператора из панели -> покупателю в его канал."""
    if conv.channel != "telegram":
        return  # web/cli: покупатель увидит ответ в истории; WhatsApp добавим позже
    _send("operator_reply", "telegram", conv.external_user_id, render(text, "telegram"))