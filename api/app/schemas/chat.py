from typing import Literal

from pydantic import BaseModel, Field

Channel = Literal["telegram", "web", "whatsapp", "instagram", "cli"]


class ChatRequest(BaseModel):
    store_id: int
    channel: Channel
    external_user_id: str = Field(min_length=1, max_length=100, description="id покупателя в канале")
    message: str = Field(min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str
    language: str | None
    intent: str | None
    tools_used: list[str]
    thread_id: str
    latency_ms: int
    status: str = "bot"
    reply_format: str = "markdown"