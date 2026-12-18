import json
from pathlib import Path
from typing import Literal

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from pydantic import BaseModel, Field

from app.agent.llm import understand_llm

PROMPT_VERSION = "understand_v3"
PROMPTS_DIR = Path(__file__).parent / "prompts"

Intent = Literal["product", "faq", "order", "handoff", "offtopic", "smalltalk"]


class ExtractedFilters(BaseModel):
    gender: Literal["female", "male", "unisex"] | None = None
    concentration: Literal["EDP", "EDT", "EDC", "Parfum"] | None = None
    min_price: float | None = None
    max_price: float | None = None


class Understanding(BaseModel):
    language: Literal["az", "ru", "en", "mixed"] = Field(description="Язык последнего сообщения покупателя")
    intent: Intent = Field(description="Намерение покупателя")
    search_query_ru: str | None = Field(default=None, description="Поисковый запрос на русском без фильтров; только для intent=product")
    filters: ExtractedFilters = Field(default_factory=ExtractedFilters, description="Фильтры, названные покупателем явно")
    handoff_reason: str | None = Field(default=None, description="Почему нужен оператор; только для intent=handoff")


def build_understand_chain(attribute_schema: dict, version: str = PROMPT_VERSION):
    """version можно передать явно — так eval сравнивает две версии промпта (A/B)."""
    system = (PROMPTS_DIR / f"{version}.md").read_text(encoding="utf-8")
    prompt = ChatPromptTemplate.from_messages([
        ("system", system),
        MessagesPlaceholder("messages"),  # история диалога + последнее сообщение
    ]).partial(attribute_schema=json.dumps(attribute_schema, ensure_ascii=False))

    chain = prompt | understand_llm.with_structured_output(Understanding)  # LCEL
    return chain.with_config(run_name="understand", metadata={"prompt_version": version})