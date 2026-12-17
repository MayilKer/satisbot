from pathlib import Path

from app.agent.nodes import AGENT_PROMPT_VERSION

PROMPTS = Path(__file__).resolve().parent.parent / "app" / "agent" / "prompts"


def test_agent_prompt_has_all_placeholders():
    text = (PROMPTS / f"{AGENT_PROMPT_VERSION}.md").read_text(encoding="utf-8")
    for placeholder in ("{language}", "{hint}", "{profile}"):
        assert placeholder in text, f"{AGENT_PROMPT_VERSION}.md: нет {placeholder}"