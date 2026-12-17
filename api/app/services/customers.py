from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conversation, Customer

MAX_RECENT_QUERIES = 5
MAX_FIELD = 100  # обрезаем поля, которые попадают в промпт


def get_or_create_customer(db: Session, conv: Conversation) -> Customer:
    c = db.scalar(select(Customer).where(
        Customer.store_id == conv.store_id,
        Customer.channel == conv.channel,
        Customer.external_user_id == conv.external_user_id,
    ))
    if c is None:
        c = Customer(store_id=conv.store_id, channel=conv.channel,
                     external_user_id=conv.external_user_id, preferences={}, orders_count=0)
        db.add(c)
        db.flush()
    return c


def find_customer(db: Session, thread_id: str) -> Customer | None:
    conv = db.scalar(select(Conversation).where(Conversation.thread_id == thread_id))
    if conv is None:
        return None
    return db.scalar(select(Customer).where(
        Customer.store_id == conv.store_id,
        Customer.channel == conv.channel,
        Customer.external_user_id == conv.external_user_id,
    ))


def mask_phone(phone: str) -> str:
    """'+994557654321' -> '+994 55 ••• •• 21'. Не звёздочки: ** в Markdown — это жирный шрифт."""
    return f"{phone[:4]} {phone[4:6]} ••• •• {phone[-2:]}"


def remember_contacts(c: Customer, name: str, phone: str, address: str | None) -> None:
    c.name = name[:MAX_FIELD]
    c.phone = phone
    if address:
        c.address = address[:200]
    c.orders_count = (c.orders_count or 0) + 1


def remember_preferences(c: Customer, filters: dict, query: str | None) -> None:
    """Запоминаем вкусы из того, что understand уже извлёк. Без лишнего вызова LLM."""
    prefs = dict(c.preferences or {})

    for key in ("gender", "concentration", "max_price"):
        if filters.get(key) is not None:
            prefs[key] = filters[key]

    if query:
        q = query.strip()[:MAX_FIELD]
        if q:
            recent = [r for r in prefs.get("recent_queries", []) if r != q]
            prefs["recent_queries"] = [q, *recent][:MAX_RECENT_QUERIES]

    c.preferences = prefs


def profile_for_prompt(c: Customer | None) -> str:
    if c is None or not (c.name or c.phone or c.preferences):
        return "Профиль пуст: покупатель новый или ещё ничего о себе не рассказал."
    lines = []
    if c.name:
        lines.append(f"- имя: {c.name}")
    if c.phone:
        source = " — покупатель сам назвал его при прошлом заказе" if c.orders_count else ""
        lines.append(f"- телефон сохранён: {mask_phone(c.phone)}{source}")
    if c.address:
        lines.append(f"- адрес сохранён: {c.address}")
    if c.orders_count:
        lines.append(f"- заказов через бота: {c.orders_count}")
    p = c.preferences or {}
    if p.get("gender"):
        lines.append(f"- обычно ищет ароматы: {p['gender']}")
    if p.get("max_price"):
        lines.append(f"- бюджет обычно до {p['max_price']} AZN")
    if p.get("recent_queries"):
        lines.append("- недавно искал: " + "; ".join(p["recent_queries"]))
    return "\n".join(lines)