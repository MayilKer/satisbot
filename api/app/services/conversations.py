from sqlalchemy import select

from app.db.models import Conversation

from datetime import datetime


def hours_since(prev: datetime | None, now: datetime) -> float:
    """Сколько часов прошло с прошлого сообщения. Нет прошлого — 0. Часы «назад» (сбой времени) — тоже 0."""
    if prev is None:
        return 0.0
    return max(0.0, (now - prev).total_seconds() / 3600)

def get_or_create(db, store_id: int, channel: str, external_user_id: str) -> Conversation:
    thread_id = f"{store_id}:{channel}:{external_user_id}"
    conv = db.scalar(select(Conversation).where(Conversation.thread_id == thread_id))
    if conv is None:
        conv = Conversation(store_id=store_id, thread_id=thread_id, channel=channel,
                            external_user_id=external_user_id)
        db.add(conv)
        db.flush()  # получить conv.id до commit
    return conv


def graph_config(conv: Conversation, run_name: str = "chat_turn") -> dict:
    return {
        "configurable": {"thread_id": conv.thread_id},
        "run_name": run_name,
        "metadata": {"store_id": conv.store_id, "channel": conv.channel},
        "recursion_limit": 25,
    }