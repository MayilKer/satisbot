import html
import re

BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.S)

FORMAT = {"telegram": "telegram_html"}  # остальные каналы получают Markdown как есть


def render(text: str, channel: str) -> str:
    """Текст бота (Markdown) -> формат канала. История диалога остаётся в Markdown."""
    if channel == "telegram":
        safe = html.escape(text, quote=False)       # 1) сначала экранируем < > &
        return BOLD_RE.sub(r"<b>\1</b>", safe)      # 2) потом добавляем свои теги
    return text


def reply_format(channel: str) -> str:
    return FORMAT.get(channel, "markdown")