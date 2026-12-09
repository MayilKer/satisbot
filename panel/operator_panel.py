import os

import httpx
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")
STORE_ID = int(os.environ.get("STORE_ID", "2"))

STATUS_LABEL = {"waiting_operator": "🔴 ждёт ответа", "operator": "🟢 у оператора"}
AVATAR = {"customer": "👤", "bot": "🤖", "operator": "🧑‍💼"}

st.set_page_config(page_title="SatışBot — оператор", page_icon="💬", layout="wide")


def api(method: str, path: str, **kwargs):
    """Запрос к API. При ошибке показывает её на странице и возвращает None."""
    try:
        r = httpx.request(method, f"{API_URL}{path}", timeout=60, **kwargs)
    except httpx.HTTPError as e:
        st.error(f"API недоступен: {e}")
        st.stop()
    if r.status_code >= 400:
        st.error(f"Ошибка {r.status_code}: {r.json().get('detail', r.text)}")
        return None
    return r.json()


@st.fragment(run_every=5)  # перезапускается сама каждые 5 секунд
def show_history(conv_id: int):
    """История диалога. Обновляется без перезагрузки всей страницы."""
    data = api("GET", f"/handoffs/{conv_id}/messages")
    if data is None:
        return
    conv = data["conversation"]
    st.subheader(f"{conv['channel']}:{conv['external_user_id']}")
    st.caption(f"Причина передачи: {conv['handoff_reason'] or '—'}")

    for m in data["messages"]:
        with st.chat_message(m["role"], avatar=AVATAR[m["role"]]):
            st.write(m["text"])
    for text in conv["pending_messages"]:  # написанное покупателем во время паузы, ещё без ответа
        with st.chat_message("customer", avatar=AVATAR["customer"]):
            st.write(text)
            st.caption("новое сообщение")


@st.fragment(run_every=10)
def queue_badge(known_ids: set):
    """Подсказка о новых диалогах в очереди."""
    queue = api("GET", "/handoffs", params={"store_id": STORE_ID}) or []
    new = [c for c in queue if c["id"] not in known_ids]
    if new:
        st.info(f"🔔 Новых диалогов в очереди: {len(new)}. Нажмите «🔄 Обновить».")


head, refresh = st.columns([5, 1])
head.title("💬 Очередь оператора")
refresh.button("🔄 Обновить")  # любой клик перезапускает скрипт, этого достаточно

queue = api("GET", "/handoffs", params={"store_id": STORE_ID}) or []
if not queue:
    st.success("Очередь пуста: все диалоги у бота.")
    st.stop()

left, right = st.columns([1, 2])

with left:
    labels = {c["id"]: f"{STATUS_LABEL[c['status']]} · {c['channel']}:{c['external_user_id']}" for c in queue}
    conv_id = st.radio("Диалоги", list(labels), format_func=labels.get)
    queue_badge({c["id"] for c in queue})

with right:
    show_history(conv_id)  # история + новые сообщения, обновляются сами

    # Форма вне фрагмента: автообновление не сотрёт набираемый текст
    with st.form("reply_form", clear_on_submit=True):
        text = st.text_area("Ответ покупателю", height=100)
        col_send, col_release = st.columns(2)
        send = col_send.form_submit_button("Отправить", type="primary", use_container_width=True)
        release = col_release.form_submit_button("Вернуть боту", use_container_width=True)

    if send:
        if not text.strip():
            st.warning("Напишите ответ")
        elif api("POST", f"/handoffs/{conv_id}/reply", json={"text": text}) is not None:
            st.rerun()

    if release:
        if api("POST", f"/handoffs/{conv_id}/release", json={"text": text.strip() or None}) is not None:
            st.rerun()