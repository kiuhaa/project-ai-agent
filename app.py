import os
import sqlite3
from time import perf_counter
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from openai import APIError

st.set_page_config(page_title="Поддержка курсов", page_icon="📚")
root = Path(__file__).resolve().parent
load_dotenv(root / ".env")
if not os.getenv("DEEPSEEK_API_KEY"):
    st.error("Добавьте DEEPSEEK_API_KEY в файл .env и перезапустите приложение.")
    st.stop()

from agent import chat, create_state
from manual_log import append_turn, new_log


def demo_database():
    # Каждый сеанс работает со своей копией данных.
    db = sqlite3.connect(":memory:", check_same_thread=False)
    sql = (root / "shop" / "shop.sql").read_text(encoding="utf-8-sig")
    db.executescript(sql)
    return db


def new_chat():
    st.session_state.agent = create_state()
    st.session_state.history = []
    st.session_state.log_path = new_log()
    st.session_state.log_failed = False


s = st.session_state
if "db" not in s:
    s.db = demo_database()
    new_chat()

if "log_path" not in s:
    s.log_path = new_log()
    s.log_failed = False

with st.sidebar:
    st.header("Учебный магазин")
    st.caption("Дата магазина · 15 декабря 2026")
    if st.button("Новый чат", use_container_width=True):
        new_chat()
    st.caption("История и email очистятся. Изменения заказов сохранятся в этом сеансе.")

    st.caption("Сообщения, email и данные заказов сохраняются локально. Новый чат и сброс не удаляют файлы.")
    with st.expander("Журнал диалога"):
        st.code("results/manual/" + s.log_path.name, language=None)
        st.caption("Файл создаётся после первого сообщения. Используйте учебные данные.")
    if s.log_failed:
        st.warning("Часть диалога не записалась на диск. Проверьте права на папку и свободное место.")

    st.subheader("Покупатель")
    st.text(s.agent["email"] or "Email пока не указан")
    st.caption("Пример адреса из задания")
    st.code("anna.belova@example.com", language=None)

    st.subheader("За этот диалог")
    left, right = st.columns(2)
    left.metric("Запросы", len(s.history))
    right.metric("Токены", sum(turn["tokens"] or 0 for turn in s.history))
    show_steps = st.checkbox("Показать шаги агента")

    with st.expander("Повторить демонстрацию"):
        st.write("Сброс удалит историю и восстановит исходные заказы в этом сеансе.")
        if st.button("Сбросить учебные данные"):
            s.db.close()
            s.db = demo_database()
            new_chat()
            st.rerun()

st.title("Поддержка курсов")
st.caption("Заказы · Возвраты · Сертификаты")
question = None

if not s.history:
    st.write("Что хотите узнать? Выберите пример или напишите свой вопрос.")
    for example in ["Покажи мои заказы", "Сколько стоит курс SQL с нуля?", "Как получить сертификат?"]:
        if st.button(example, use_container_width=True):
            question = example

for turn in s.history:
    st.chat_message("user").text(turn["question"])
    with st.chat_message("assistant"):
        st.markdown(turn["answer"] or "Не удалось получить ответ.")
        if show_steps and turn["tokens"] is None:
            st.caption("DeepSeek · расход токенов неизвестен")
        elif show_steps:
            source = "DeepSeek" if turn["tokens"] else "Python"
            st.caption(f"{source} · {turn['tokens']} токенов · {turn['time']:.2f} с")
            for step in turn["trace"]:
                names = [tool["name"] for tool in step["tools"]]
                st.text(f"Шаг {step['step']} · {', '.join(names) or 'Ответ модели'}")

# Кнопки отправляют обычные сообщения в chat(). Условия проверяет агент.
pending = s.agent["pending_action"]
if pending:
    yes, no = st.columns(2)
    label = "Подтвердить возврат" if pending["action"] == "refund" else "Получить сертификат"
    if yes.button(label, type="primary", key=f"yes_{len(s.history)}"):
        question = "Подтверждаю"
    if no.button("Отмена", key=f"no_{len(s.history)}"):
        question = "Отмена"

typed = st.chat_input(
    "Введите вопрос или email" if not pending else "Выберите действие выше", disabled=bool(pending)
)
if typed:
    question = typed.strip()

if question:
    started = perf_counter()
    state = s.agent.copy()
    try:
        with st.spinner("Проверяю…"):
            result = chat(s.db, state, question)
    except APIError as error:
        result = dict(
            answer=f"Ошибка DeepSeek ({getattr(error, 'status_code', None) or 'сеть'}). Проверьте подключение, ключ и баланс.",
            status="api_error", time=round(perf_counter() - started, 2), tokens=None, trace=[],
        )
    else:
        if state.get("offer"):
            result["answer"] += " Ответьте «Да» для перехода к подтверждению или «Нет» для отказа."
        s.agent = state

    # Пишем один раз после обработки, а не при каждой перерисовке истории.
    turn = {"question": question, **result}
    s.history.append(turn)
    try:
        append_turn(s.log_path, turn, len(s.history))
    except (OSError, ValueError, TypeError):
        s.log_failed = True
    st.rerun()
