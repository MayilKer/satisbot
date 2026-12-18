"""Модели для разных задач. Настройки скорости — в config/.env, чтобы сравнивать без правки кода.

understand — классификация: быстро и без размышлений.
agent — ответ покупателю и вызовы tools: уровень effort подбираем замерами и eval.
"""
from langchain_anthropic import ChatAnthropic

from app.config import settings

understand_llm = ChatAnthropic(
    model=settings.llm_model,
    api_key=settings.anthropic_api_key,
    effort=settings.understand_effort,
    thinking={"type": "disabled"},  # классификации thinking не нужен; на Haiku 5.5 допустимо при effort <= high
)

agent_llm = ChatAnthropic(
    model=settings.llm_model,
    api_key=settings.anthropic_api_key,
    effort=settings.agent_effort,
)