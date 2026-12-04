from langchain_core.messages import AIMessage, HumanMessage


def clean_text(text: str) -> str:
    """Убирает «осколки» байтов и пробелы по краям."""
    return text.encode("utf-8", "surrogateescape").decode("utf-8", "ignore").strip()


def text_of(message) -> str:
    """У Claude content бывает строкой или списком блоков — достаём текст."""
    if isinstance(message.content, str):
        return message.content
    return "".join(b.get("text", "") for b in message.content if isinstance(b, dict))


def tools_used_this_turn(messages) -> list[str]:
    names = []
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            break
        if isinstance(m, AIMessage) and m.tool_calls:
            names.extend(c["name"] for c in m.tool_calls)
    return list(reversed(names))