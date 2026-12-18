"""SatışBot — панель оператора.

Всё обновляется само (fragments с run_every), кнопка «Обновить» не нужна.
Язык интерфейса: RU / AZ / EN (запоминается в адресе страницы: ?lang=az).
"""
import html
import os
import re
from datetime import datetime, timedelta, timezone

import httpx
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")
STORE_ID = int(os.environ.get("STORE_ID", "2"))
BAKU = timezone(timedelta(hours=4))  # в Азербайджане нет перехода на летнее время

CHAT_HEIGHT = 480      # высота окна переписки, px: прокрутка внутри, страница не прыгает
DIALOGS_EVERY = 3      # как часто (сек) обновлять очередь и переписку
ORDERS_EVERY = 10      # как часто (сек) обновлять заказы
STATS_EVERY = 5        # как часто (сек) обновлять счётчики в шапке

LANGS = {"ru": "RU", "az": "AZ", "en": "EN"}
CHANNEL_ICON = {"telegram": "✈️", "web": "🌐", "whatsapp": "💬", "instagram": "📷", "cli": "⌨️"}

# ---------- тексты интерфейса ----------

TEXTS = {
    "ru": {
        "title": "SatışBot · панель оператора",
        "tab_dialogs": "💬 Диалоги", "tab_orders": "📦 Заказы",
        "waiting": "ждут ответа", "with_operator": "у оператора", "new_orders": "новых заказов",
        "queue": "Очередь", "empty_title": "Очередь пуста",
        "empty_text": "Все диалоги ведёт бот. Новые появятся здесь сами.",
        "st_waiting_operator": "ждёт ответа", "st_operator": "у оператора", "st_bot": "у бота",
        "reason": "Причина передачи", "new_msg": "новое",
        "role_customer": "Покупатель", "role_bot": "Бот", "role_operator": "Менеджер",
        "input": "Ответ покупателю… (Enter — отправить)",
        "templates": "⚡ Шаблоны", "release": "↩️ Вернуть боту",
        "new_dialog": "Новый диалог ждёт ответа", "min_ago": "{n} мин", "h_ago": "{n} ч",
        "api_down": "API недоступен", "error": "Ошибка",
        "status_new": "🆕 Новые", "status_confirmed": "✅ Подтверждённые", "status_cancelled": "❌ Отменённые",
        "no_orders": "Заявок нет.", "confirm": "✅ Подтвердить", "cancel": "❌ Отменить",
        "no_price": "цена не указана", "free": "бесплатно", "dialog": "диалог",
        "pickup": "самовывоз", "courier": "курьер", "region": "регион",
    },
    "az": {
        "title": "SatışBot · operator paneli",
        "tab_dialogs": "💬 Dialoqlar", "tab_orders": "📦 Sifarişlər",
        "waiting": "cavab gözləyir", "with_operator": "operatorda", "new_orders": "yeni sifariş",
        "queue": "Növbə", "empty_title": "Növbə boşdur",
        "empty_text": "Bütün dialoqları bot aparır. Yeniləri burada özü görünəcək.",
        "st_waiting_operator": "cavab gözləyir", "st_operator": "operatorda", "st_bot": "botda",
        "reason": "Ötürülmə səbəbi", "new_msg": "yeni",
        "role_customer": "Alıcı", "role_bot": "Bot", "role_operator": "Menecer",
        "input": "Alıcıya cavab… (Enter — göndər)",
        "templates": "⚡ Şablonlar", "release": "↩️ Bota qaytar",
        "new_dialog": "Yeni dialoq cavab gözləyir", "min_ago": "{n} dəq", "h_ago": "{n} saat",
        "api_down": "API əlçatan deyil", "error": "Xəta",
        "status_new": "🆕 Yeni", "status_confirmed": "✅ Təsdiqlənmiş", "status_cancelled": "❌ Ləğv edilmiş",
        "no_orders": "Sifariş yoxdur.", "confirm": "✅ Təsdiqlə", "cancel": "❌ Ləğv et",
        "no_price": "qiymət göstərilməyib", "free": "pulsuz", "dialog": "dialoq",
        "pickup": "özün götürmə", "courier": "kuryer", "region": "region",
    },
    "en": {
        "title": "SatışBot · operator panel",
        "tab_dialogs": "💬 Dialogs", "tab_orders": "📦 Orders",
        "waiting": "waiting", "with_operator": "with operator", "new_orders": "new orders",
        "queue": "Queue", "empty_title": "Queue is empty",
        "empty_text": "The bot is handling all dialogs. New ones will appear here automatically.",
        "st_waiting_operator": "waiting", "st_operator": "with operator", "st_bot": "with bot",
        "reason": "Handoff reason", "new_msg": "new",
        "role_customer": "Customer", "role_bot": "Bot", "role_operator": "Manager",
        "input": "Reply to the customer… (Enter to send)",
        "templates": "⚡ Templates", "release": "↩️ Return to bot",
        "new_dialog": "A new dialog is waiting", "min_ago": "{n} min", "h_ago": "{n} h",
        "api_down": "API is unavailable", "error": "Error",
        "status_new": "🆕 New", "status_confirmed": "✅ Confirmed", "status_cancelled": "❌ Cancelled",
        "no_orders": "No orders.", "confirm": "✅ Confirm", "cancel": "❌ Cancel",
        "no_price": "no price", "free": "free", "dialog": "dialog",
        "pickup": "pickup", "courier": "courier", "region": "region",
    },
}

# Шаблоны ответов покупателю: на всех трёх языках, ведь покупатель пишет на своём
TEMPLATES = {
    "az": [
        "Salam! Mən mağazanın menecerəm, sizi dinləyirəm 🙂",
        "Bir dəqiqə, yoxlayıram.",
        "Sifarişinizi qəbul etdik, tezliklə sizinlə əlaqə saxlayacağıq.",
        "Təşəkkür edirik! Başqa sualınız olsa, yazın 🙂",
    ],
    "ru": [
        "Здравствуйте! Я менеджер магазина, слушаю вас 🙂",
        "Минутку, сейчас проверю.",
        "Заказ принят, скоро с вами свяжемся.",
        "Спасибо! Если будут вопросы, пишите 🙂",
    ],
    "en": [
        "Hello! I'm the store manager, how can I help? 🙂",
        "One moment, let me check.",
        "Your order is received, we will contact you soon.",
        "Thank you! Write to us if you have any questions 🙂",
    ],
}

CSS = """
<style>
.block-container {padding-top: 3.5rem; padding-bottom: 1.5rem;}
.sb-title {font-size: 1.6rem; font-weight: 700; margin: 0;}
.sb-stats {display: flex; gap: .5rem; flex-wrap: wrap; justify-content: flex-end;}
.sb-chip {display: inline-flex; align-items: center; gap: .35rem; padding: .25rem .7rem;
          border-radius: 999px; font-size: .85rem; background: rgba(128,128,128,.14);
          white-space: nowrap;}
.sb-chip b {font-size: .95rem;}
.sb-red {background: rgba(239,68,68,.18);}
.sb-green {background: rgba(34,197,94,.18);}
.sb-blue {background: rgba(59,130,246,.18);}

.sb-head {display: flex; align-items: center; justify-content: space-between; gap: .75rem;
          padding: .6rem .9rem; border-radius: .75rem; background: rgba(128,128,128,.10);
          margin-bottom: .25rem;}
.sb-who {font-weight: 650; font-size: 1.05rem;}
.sb-reason {font-size: .82rem; opacity: .75; margin-top: .15rem;}

.sb-row {display: flex; margin: .1rem 0;}
.sb-row.customer {justify-content: flex-start;}
.sb-row.bot, .sb-row.operator {justify-content: flex-end;}
.sb-bubble {max-width: 78%; padding: .5rem .8rem; border-radius: 1rem; line-height: 1.45;
            font-size: .95rem; overflow-wrap: anywhere;}
.sb-row.customer .sb-bubble {background: rgba(128,128,128,.18); border-bottom-left-radius: .3rem;}
.sb-row.bot .sb-bubble {background: rgba(59,130,246,.20); border-bottom-right-radius: .3rem;}
.sb-row.operator .sb-bubble {background: rgba(34,197,94,.22); border-bottom-right-radius: .3rem;}
.sb-row.pending .sb-bubble {box-shadow: inset 0 0 0 1.5px rgba(239,68,68,.75);}
.sb-meta {font-size: .72rem; opacity: .6; margin-bottom: .15rem;}

[class*="st-key-conv_"] button {justify-content: flex-start; text-align: left;}
[class*="st-key-conv_"] button div {justify-content: flex-start;}

.sb-empty {text-align: center; padding: 4rem 1rem; border-radius: 1rem;
           background: rgba(128,128,128,.08);}
.sb-empty .big {font-size: 2.6rem;}
.sb-empty .t {font-size: 1.15rem; font-weight: 650; margin-top: .4rem;}
.sb-empty .s {opacity: .7; margin-top: .25rem;}
</style>
"""


# ---------- помощники ----------

def lang() -> str:
    value = st.session_state.get("lang") or st.session_state.get("_lang_last", "ru")
    return value if value in LANGS else "ru"


def t(key: str, **kw) -> str:
    text = TEXTS[lang()].get(key) or TEXTS["ru"].get(key, key)
    return text.format(**kw) if kw else text


def api(method: str, path: str, **kwargs):
    """Запрос к API. При ошибке запоминает её (покажем на странице) и возвращает None."""
    try:
        r = httpx.request(method, f"{API_URL}{path}", timeout=60, **kwargs)
    except httpx.HTTPError as e:
        st.session_state["_flash"] = f"{t('api_down')}: {e}"
        return None
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        st.session_state["_flash"] = f"{t('error')} {r.status_code}: {detail}"
        return None
    return r.json()


def show_flash():
    msg = st.session_state.pop("_flash", None)
    if msg:
        st.error(msg, icon="⚠️")


def parse_time(iso):
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def fmt_time(iso) -> str:
    """'2026-12-12T11:07:00+00:00' -> '12.12 15:07' по Баку."""
    dt = parse_time(iso)
    return dt.astimezone(BAKU).strftime("%d.%m %H:%M") if dt else ""


def ago(iso) -> str:
    dt = parse_time(iso)
    if not dt:
        return ""
    minutes = max(0, int((datetime.now(timezone.utc) - dt).total_seconds() // 60))
    return t("min_ago", n=minutes) if minutes < 60 else t("h_ago", n=minutes // 60)


def esc(text) -> str:
    """Текст покупателя — чужие данные: экранируем, потом добавляем только свои теги."""
    s = html.escape(str(text or ""))
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)  # **жирный** от бота
    return s.replace("\n", "<br>")


def who(c: dict) -> str:
    return f"{CHANNEL_ICON.get(c.get('channel'), '•')} {c.get('external_user_id', '?')}"


def scroll_box(height: int):
    """Окно фиксированной высоты со своей прокруткой; само уезжает вниз (Streamlit ≥ 1.56)."""
    try:
        return st.container(height=height, border=True, autoscroll=True)
    except TypeError:  # старый Streamlit: прокрутка есть, автопрокрутки нет
        return st.container(height=height, border=True)


def segmented(label, options, key, format_func, default):
    """Переключатель, в котором всегда выбран один вариант."""
    kw = dict(options=options, format_func=format_func, key=key, default=default,
              label_visibility="collapsed")
    try:
        return st.segmented_control(label, required=True, **kw)
    except TypeError:  # Streamlit < 1.56: нет required
        return st.segmented_control(label, **kw)


# ---------- действия (callbacks: выполняются до перерисовки) ----------

def send_text(conv_id: int, text: str):
    text = (text or "").strip()
    if text:
        api("POST", f"/handoffs/{conv_id}/reply", json={"text": text})


def on_submit(conv_id: int, key: str):
    send_text(conv_id, st.session_state.get(key))


def release(conv_id: int):
    if api("POST", f"/handoffs/{conv_id}/release", json={"text": None}) is not None:
        st.session_state.pop("conv_id", None)


def select(conv_id: int):
    st.session_state["conv_id"] = conv_id


def set_order_status(order_id: int, status: str):
    api("POST", f"/orders/{order_id}/status", json={"status": status})


def remember_lang():
    """Запоминаем язык: в сессии и в адресе страницы (обновление страницы его не сбросит)."""
    value = lang()
    st.session_state["_lang_last"] = value
    if st.query_params.get("lang") != value:
        st.query_params["lang"] = value


# ---------- шапка ----------

@st.fragment(run_every=STATS_EVERY)
def stats():
    queue = api("GET", "/handoffs", params={"store_id": STORE_ID})
    orders = api("GET", "/orders", params={"store_id": STORE_ID, "status": "new"})
    st.session_state.pop("_flash", None)  # ошибки API покажет вкладка, в шапке не дублируем
    if queue is None or orders is None:
        return
    waiting = sum(1 for c in queue if c.get("status") == "waiting_operator")
    st.html(
        f'<div class="sb-stats">'
        f'<span class="sb-chip sb-red">🔴 <b>{waiting}</b> {t("waiting")}</span>'
        f'<span class="sb-chip sb-green">🟢 <b>{len(queue) - waiting}</b> {t("with_operator")}</span>'
        f'<span class="sb-chip sb-blue">📦 <b>{len(orders)}</b> {t("new_orders")}</span>'
        f'</div>'
    )


def header():
    left, mid, right = st.columns([5, 4, 2], vertical_alignment="center")
    left.html(f'<p class="sb-title">💬 {t("title")}</p>')
    with mid:
        stats()
    with right:
        segmented("Language", list(LANGS), "lang", LANGS.get, st.session_state["_lang_init"])


# ---------- вкладка «Диалоги» ----------

def notify_new(queue: list):
    """Всплывающее уведомление, когда в очереди появился новый ждущий диалог."""
    waiting = {c["id"] for c in queue if c.get("status") == "waiting_operator"}
    seen = st.session_state.get("_seen")
    if seen is not None and waiting - seen:
        st.toast(t("new_dialog"), icon="🔔")
    st.session_state["_seen"] = (seen or set()) | waiting


def queue_list(queue: list, current: int):
    st.caption(t("queue"))
    with st.container(height=CHAT_HEIGHT + 120, border=False):
        for c in queue:
            icon = "🔴" if c.get("status") == "waiting_operator" else "🟢"
            since = ago(c.get("last_message_at") or c.get("updated_at"))
            label = f"{icon} {who(c)}" + (f" · {since}" if since else "")
            st.button(label, key=f"conv_{c['id']}", width="stretch",
                      type="primary" if c["id"] == current else "secondary",
                      on_click=select, args=(c["id"],))


def bubble(role: str, text: str, when=None, pending=False) -> str:
    name = {"customer": t("role_customer"), "bot": t("role_bot"), "operator": t("role_operator")}.get(role, role)
    meta = name + (f" · {fmt_time(when)}" if when else "") + (f" · 🆕 {t('new_msg')}" if pending else "")
    css = role if role in ("customer", "bot", "operator") else "customer"
    return (f'<div class="sb-row {css}{" pending" if pending else ""}"><div class="sb-bubble">'
            f'<div class="sb-meta">{html.escape(meta)}</div>{esc(text)}</div></div>')


def chat(conv_id: int):
    data = api("GET", f"/handoffs/{conv_id}/messages")
    if data is None:
        return
    conv = data.get("conversation", {})
    status = conv.get("status", "")
    chip = {"waiting_operator": "sb-red", "operator": "sb-green"}.get(status, "")
    reason = conv.get("handoff_reason")
    st.html(
        f'<div class="sb-head"><div><div class="sb-who">{html.escape(who(conv))}</div>'
        + (f'<div class="sb-reason">{t("reason")}: {html.escape(str(reason))}</div>' if reason else "")
        + f'</div><span class="sb-chip {chip}">{html.escape(t("st_" + status) if status else "")}</span></div>'
    )

    with scroll_box(CHAT_HEIGHT):
        for m in data.get("messages", []):
            st.html(bubble(m.get("role", ""), m.get("text", ""), m.get("created_at")))
        for text in conv.get("pending_messages") or []:  # написал во время паузы, ещё без ответа
            st.html(bubble("customer", text, pending=True))

    with st.container(horizontal=True, vertical_alignment="center"):
        with st.popover(t("templates")):
            for code in (lang(), *[c for c in LANGS if c != lang()]):  # сначала язык интерфейса
                st.caption(LANGS[code])
                for i, text in enumerate(TEMPLATES[code]):
                    st.button(text, key=f"tpl_{conv_id}_{code}_{i}", width="stretch",
                              on_click=send_text, args=(conv_id, text))
        st.button(t("release"), key=f"release_{conv_id}", type="primary",
                  on_click=release, args=(conv_id,))

    # Ключ на диалог: черновик не переезжает в другой чат
    key = f"reply_{conv_id}"
    st.chat_input(t("input"), key=key, on_submit=on_submit, args=(conv_id, key))


@st.fragment(run_every=DIALOGS_EVERY)
def dialogs():
    queue = api("GET", "/handoffs", params={"store_id": STORE_ID})
    show_flash()
    if queue is None:
        return
    notify_new(queue)

    if not queue:
        st.html(f'<div class="sb-empty"><div class="big">☕</div><div class="t">{t("empty_title")}</div>'
                f'<div class="s">{t("empty_text")}</div></div>')
        return

    ids = [c["id"] for c in queue]
    current = st.session_state.get("conv_id")
    if current not in ids:  # диалог вернули боту или ещё ничего не выбрано
        current = ids[0]
        st.session_state["conv_id"] = current

    left, right = st.columns([1, 3], gap="medium")
    with left:
        queue_list(queue, current)
    with right:
        chat(current)


# ---------- вкладка «Заказы» ----------

@st.fragment(run_every=ORDERS_EVERY)
def orders_tab():
    statuses = ["new", "confirmed", "cancelled"]
    status = segmented("Status", statuses, "order_status", lambda s: t(f"status_{s}"), "new") or "new"
    orders = api("GET", "/orders", params={"store_id": STORE_ID, "status": status})
    show_flash()
    if orders is None:
        return
    if not orders:
        st.info(t("no_orders"))
        return

    for o in orders:
        with st.container(border=True):
            info, actions = st.columns([4, 1], vertical_alignment="center")

            total = f"{o['total_azn']} AZN" if o.get("total_azn") is not None else t("no_price")
            info.markdown(f"**№{o['id']} · {o.get('title', '')}** × {o.get('quantity', 1)} = **{total}**")

            delivery = t(o["delivery"]) if o.get("delivery") in ("pickup", "courier", "region") else str(o.get("delivery", ""))
            fee = o.get("delivery_fee")
            if fee is not None:
                delivery += f" ({t('free')})" if float(fee) == 0 else f" ({fee} AZN)"
            if o.get("address"):
                delivery += f": {o['address']}"
            info.text(f"👤 {o.get('customer_name', '')} · 📞 {o.get('phone', '')} · 🚚 {delivery}")
            if o.get("comment"):
                info.text(f"💬 {o['comment']}")
            info.caption(f"{fmt_time(o.get('created_at'))} · {t('dialog')} {o.get('channel', '')}:{o.get('external_user_id', '')}")

            if o.get("status") == "new":
                actions.button(t("confirm"), key=f"confirm_{o['id']}", width="stretch",
                               on_click=set_order_status, args=(o["id"], "confirmed"))
                actions.button(t("cancel"), key=f"cancel_{o['id']}", width="stretch",
                               on_click=set_order_status, args=(o["id"], "cancelled"))


# ---------- страница ----------

st.set_page_config(page_title="SatışBot", page_icon="💬", layout="wide")

if "_lang_init" not in st.session_state:  # первый заход: язык из адреса (?lang=az), иначе русский
    q = st.query_params.get("lang", "ru")
    st.session_state["_lang_init"] = st.session_state["_lang_last"] = q if q in LANGS else "ru"

st.html(CSS)
header()
remember_lang()

tab_dialogs, tab_orders = st.tabs([t("tab_dialogs"), t("tab_orders")])
with tab_dialogs:
    dialogs()
with tab_orders:
    orders_tab()