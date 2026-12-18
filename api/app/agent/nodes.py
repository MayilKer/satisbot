import json
from functools import lru_cache
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from app.agent.state import ChatState
from app.agent.tools import build_tools
from app.agent.llm import agent_llm as llm
from app.agent.understand import build_understand_chain
from app.agent.utils import text_of as text_of_message
from app.db.models import Store
from app.db.session import SessionLocal
from app.services.customers import find_customer, profile_for_prompt
from app.config import settings

AGENT_PROMPT_VERSION = "agent_v6"
AGENT_PROMPT = (Path(__file__).parent / "prompts" / f"{AGENT_PROMPT_VERSION}.md").read_text(encoding="utf-8")
# Сообщения, которые написал НЕ агент: помечаем в тексте, модель не видит поле name
SPECIAL_PREFIX = {
    "operator": "[Менеджер магазина]: ",
    "handoff": "[Система: диалог передан менеджеру] ",
}
MAX_TOOL_STEPS = 5
HISTORY_TURNS = 6  # сколько последних реплик покупателя (вместе с ответами) видит агент

HANDOFF_TEXT = {
    "az": "Sorğunuzu menecerə ötürürəm, tezliklə sizinlə əlaqə saxlayacaq.",
    "ru": "Передаю ваш вопрос менеджеру, он скоро свяжется с вами.",
    "en": "I'm passing your request to a manager, they will contact you shortly.",
}


@lru_cache
def understand_chain_for(store_id: int):
    """Одна цепочка understand на магазин: схема фильтров берётся из настроек магазина."""
    with SessionLocal() as db:
        store = db.get(Store, store_id)
        return build_understand_chain(store.attribute_schema)


# ---------- помощники для истории ----------

def mark_operator(message):
    """Модель не видит поле name, поэтому помечаем ответы менеджера и служебные сообщения прямо в тексте.
    Иначе агент считает их своими ответами и начинает их «исправлять»."""
    if isinstance(message, AIMessage) and message.name in SPECIAL_PREFIX:
        return AIMessage(content=SPECIAL_PREFIX[message.name] + text_of_message(message), name=message.name)
    return message


def strip_thinking(message):
    """Убирает подписанные блоки thinking из ответа модели: остаются текст и вызовы tools."""
    if isinstance(message, AIMessage) and isinstance(message.content, list):
        blocks = [b for b in message.content
                  if not (isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking"))]
        return message.model_copy(update={"content": blocks})
    return message


def text_only(message) -> AIMessage:
    """Ответ бота как обычный текст — для understand, которому нужен только смысл разговора."""
    if isinstance(message.content, str):
        return AIMessage(content=message.content)
    text = "".join(b.get("text", "") for b in message.content if isinstance(b, dict))
    return AIMessage(content=text)


def history_window(messages: list) -> list:
    """Окно истории для агента: начиная с HISTORY_TURNS-й с конца реплики покупателя.

    Почему не «последние N сообщений»: внутри одного хода агент добавляет вызовы tools,
    и окно «последних N» сдвигается между вызовами модели. Подписанный блок thinking
    привязан к началу разговора -> Anthropic отвечает 400. Граница по репликам покупателя
    внутри хода не двигается: новые HumanMessage появляются только в следующем ходе.
    """
    human_idx = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if not human_idx:
        return list(messages)
    start = human_idx[-HISTORY_TURNS] if len(human_idx) >= HISTORY_TURNS else human_idx[0]
    return list(messages[start:])


def conversation_only(messages: list) -> list:
    """Для understand нужен только «разговор»: реплики покупателя и текстовые ответы бота, без вызовов tools."""
    history = []
    for m in messages:
        if isinstance(m, HumanMessage):
            history.append(m)
        elif isinstance(m, AIMessage) and not m.tool_calls:
            history.append(mark_operator(m) if m.name in SPECIAL_PREFIX else text_only(m))
    history = history[-10:]
    while history and not isinstance(history[0], HumanMessage):  # диалог должен начинаться с покупателя
        history.pop(0)
    return history


# ---------- узлы ----------

def understand_node(state: ChatState) -> dict:
    u = understand_chain_for(state["store_id"]).invoke({"messages": conversation_only(state["messages"])})
    return {
        "language": u.language,
        "intent": u.intent,
        "search_query_ru": u.search_query_ru,
        "filters": u.filters.model_dump(exclude_none=True),
        "handoff_reason": u.handoff_reason,
        "steps": 0,  # новый ход — счётчик вызовов tools с нуля
    }


def agent_node(state: ChatState, config: RunnableConfig) -> dict:
    thread_id = config["configurable"]["thread_id"]  # LangGraph передаёт config в узел сам
    hint = (f"intent: {state['intent']}; поисковый запрос на русском: {state.get('search_query_ru')}; "
            f"фильтры: {state.get('filters')}")
    # профиль покупателя: длинная память, которая не выпадает из окна истории
    gap = state.get("gap_hours") or 0
    if gap >= settings.session_gap_hours:
        hint += (f"; покупатель вернулся после паузы ~{gap:.0f} ч: поздоровайся заново и отвечай на текущее сообщение. "
                 "Не ссылайся на прошлые варианты и темы, пока покупатель сам о них не спросит")
    with SessionLocal() as db:
        profile = profile_for_prompt(find_customer(db, thread_id))
    system = SystemMessage(
        AGENT_PROMPT.replace("{language}", state["language"])
        .replace("{hint}", hint)
        .replace("{profile}", profile)
    )
    # окно стабильно внутри хода: начинается с реплики покупателя и не сдвигается между вызовами tools
    window = history_window(state["messages"])
    last_human = max(i for i, m in enumerate(window) if isinstance(m, HumanMessage))
    window = [strip_thinking(m) if i < last_human else m for i, m in enumerate(window)]
    window = [mark_operator(m) for m in window]
    response = llm.bind_tools(build_tools(state["store_id"], thread_id)).invoke(
        [system, *window],
        # это config вызова LLM (имя и метаданные для LangSmith), а не config узла
        config={"run_name": "agent", "metadata": {"prompt_version": AGENT_PROMPT_VERSION}},
    )
    return {"messages": [response]}


def tools_node(state: ChatState, config: RunnableConfig) -> dict:
    """Выполняет все вызовы tools из последнего ответа агента. На КАЖДЫЙ вызов — свой ToolMessage."""
    thread_id = config["configurable"]["thread_id"]
    tools = {t.name: t for t in build_tools(state["store_id"], thread_id)}
    steps = state.get("steps", 0) + 1
    results = []
    for call in state["messages"][-1].tool_calls:
        if steps > MAX_TOOL_STEPS:
            output = {"error": "Лимит вызовов инструментов исчерпан. Ответь покупателю на основе уже найденного."}
        elif call["name"] not in tools:
            output = {"error": f"Неизвестный инструмент {call['name']}"}
        else:
            output = tools[call["name"]].invoke(call["args"])
        results.append(ToolMessage(
            content=json.dumps(output, ensure_ascii=False, default=str),
            tool_call_id=call["id"],
            name=call["name"],
        ))
    return {"messages": results, "steps": steps}


def handoff_node(state: ChatState) -> dict:
    """Сообщает покупателю, что вопрос передан менеджеру. Это сообщение остаётся в истории диалога."""
    text = HANDOFF_TEXT.get(state.get("language"), HANDOFF_TEXT["az"])
    return {"messages": [AIMessage(content=text, name="handoff")]}  # name: агент поймёт, что это не его ответ


def operator_node(state: ChatState) -> dict:
    """Пауза: граф ждёт решения оператора.
    При продолжении узел выполнится с начала, поэтому до interrupt() нет побочных эффектов."""
    decision = interrupt({"reason": state.get("handoff_reason"), "language": state.get("language")})
    # decision приходит из API: {"action": "reply" | "release", "text": str | None, "customer_messages": [str, ...]}
    new_messages = [HumanMessage(content=m) for m in decision.get("customer_messages", [])]
    if decision.get("text"):
        new_messages.append(AIMessage(content=decision["text"], name="operator"))
    return {"messages": new_messages, "operator_action": decision["action"]}


# ---------- маршруты (условные рёбра) ----------

def route_after_understand(state: ChatState) -> str:
    if state["intent"] == "handoff":
        return "handoff"
    return "agent"


def route_after_agent(state: ChatState) -> str:
    if state["messages"][-1].tool_calls:
        return "tools"
    return "end"


def route_after_operator(state: ChatState) -> str:
    if state["operator_action"] == "release":
        return "end"
    return "operator"
