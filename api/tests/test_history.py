import json

from langchain_core.messages import ToolMessage

from app.agent.nodes import DYNAMIC_TEMPLATE, STATIC_PROMPT, compact_tool_result


def tool(name: str, data) -> ToolMessage:
    return ToolMessage(content=json.dumps(data, ensure_ascii=False), tool_call_id="call_1", name=name)


def test_search_result_is_compacted():
    m = tool("search_products", [
        {"product_id": 981, "title": "Lattafa Khamrah", "price_azn": 199.0, "description_snippet": "длинное описание…"},
        {"product_id": 982, "title": "Lattafa Khamrah Qahwa", "price_azn": 139.0, "description_snippet": "…"},
    ])
    c = compact_tool_result(m)
    assert c.content.startswith("[показано ранее")
    assert "id 981: Lattafa Khamrah — 199.0 AZN; id 982: Lattafa Khamrah Qahwa — 139.0 AZN" in c.content
    assert c.tool_call_id == "call_1"  # связь с вызовом tool обязана сохраниться
    assert "описание" not in c.content


def test_compaction_is_deterministic():
    m = tool("search_products", [{"product_id": 1, "title": "A", "price_azn": 10}])
    assert compact_tool_result(m).content == compact_tool_result(m).content


def test_order_tools_are_not_touched():
    m = tool("preview_order", {"total_azn": 64, "delivery_fee_azn": 5})
    assert compact_tool_result(m).content == m.content


def test_errors_and_non_json_are_not_touched():
    m = tool("search_products", {"error": "Поиск временно недоступен"})
    assert compact_tool_result(m).content == m.content
    raw = ToolMessage(content="не json", tool_call_id="x", name="search_products")
    assert compact_tool_result(raw).content == "не json"


def test_prompt_split_static_has_no_placeholders():
    for placeholder in ("{language}", "{hint}", "{profile}"):
        assert placeholder not in STATIC_PROMPT, f"{placeholder} в кэшируемой части сломает кэш"
        assert placeholder in DYNAMIC_TEMPLATE