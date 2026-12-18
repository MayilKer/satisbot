from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_url: str
    qdrant_url: str
    anthropic_api_key: str = ""
    llm_model: str = "claude-haiku-5-5"
    voyage_api_key: str = ""
    embedding_model: str = "voyage-4"
    rerank_model: str = "rerank-2.5"
    chat_rate_limit: int = 20  # сообщений в минуту на пользователя
    n8n_events_url: str = ""
    events_secret: str = ""
    session_gap_hours: float = 6.0  # после такой паузы бот начинает разговор заново
    understand_effort: str = "low"     # классификация: -1 с p50, understand_eval 22/22
    agent_effort: str = "medium"       # low не дал измеримого выигрыша; вернёмся после eval качества (Шаг 5)
    agent_prompt_version: str = "agent_v7"


settings = Settings()