"""Сведения для модели и ответы, где нужны точные суммы или даты."""

import re
from tools import check_certificate, check_refund

COURSES = {"open": "набор открыт", "running": "идёт", "finished": "завершён"}
ORDERS = {"paid": "оплачен", "cancelled": "отменён", "refunded": "возвращён"}


def orders_for(db, email):
    rows = db.execute(
        """
        SELECT o.id, c.title, o.amount, o.status, o.created_at, o.progress_pct,
               c.start_date, c.status, c.price, r.created_at, s.created_at
        FROM orders o JOIN customers u ON u.id=o.customer_id
        JOIN courses c ON c.id=o.course_id
        LEFT JOIN refunds r ON r.order_id=o.id
        LEFT JOIN certificates s ON s.order_id=o.id
        WHERE u.email=? COLLATE NOCASE ORDER BY o.created_at DESC, o.id
    """,
        (email,),
    )
    result = {}
    for oid, title, amount, status, date, progress, start, course, price, refund, cert in rows:
        allowed, reason = check_refund(db, email, oid)
        eligible, detail = check_certificate(db, email, oid)
        result[oid] = dict(
            order_id=oid,
            title=title,
            amount=amount,
            status=status,
            payment_date=date if status != "cancelled" else None,
            progress_pct=progress,
            course_start_date=start,
            course_status=COURSES[course],
            price=price,
            refund_date=refund,
            certificate_date=cert,
            certificate_allowed=eligible,
            certificate_info=detail,
            refund_allowed=allowed,
            refund_reason=reason,
        )
    return result


def summary(orders, certificates_only=False):
    if not orders:
        return "Заказы не найдены.", None
    lines = [
        "Заказ | Курс | Статус | Цена, ₽ | Оплачено, ₽ | Скидка | Прогресс | Возврат | Сертификат",
        "---|---|---|---:|---:|---:|---:|---|---",
    ]
    spent = saved = 0
    available = []
    for oid, row in orders.items():
        status = row["status"]
        price = row["price"]
        amount = 0 if status == "cancelled" else row["amount"]
        if status == "paid":
            spent += amount
            saved += price - amount
        discount = "—" if status == "cancelled" or not price else f"{100*(price-amount)/price:g}%"
        progress = row["progress_pct"]
        cert = row["certificate_info"]
        if row["certificate_allowed"]:
            cert = "Доступен"
            available.append(oid)
        elif status != "paid":
            cert = "Недоступен"
        elif not row["certificate_date"]:
            cert = f"Осталось {80-progress} п. п."
        refund = f"Да, {amount} ₽" if row["refund_allowed"] else "Нет"
        if row["refund_date"]:
            refund = "Возвращено " + row["refund_date"]
        lines.append(
            f"{oid} | {row['title']} | {ORDERS[status]} | {price} | {amount} | "
            f"{discount} | {progress}% | {refund} | {cert}"
        )
    lines += [
        "",
        f"Расходы с учётом возвратов — {spent} ₽. Экономия по действующим заказам — {saved} ₽.",
        "Для сертификата нужен оплаченный заказ и прогресс от 80%.",
    ]
    offer = None
    if certificates_only and len(available) == 1:
        offer = {"action": "certificate", "order_id": available[0]}
        lines.append(f"Оформить сертификат по {available[0]}?")
    return "\n".join(lines), offer


def normalize(text):
    return " ".join(re.findall(r"[а-яa-z0-9]+", text.lower().replace("ё", "е")))


def named_courses(db, question):
    text = " " + normalize(question) + " "
    found = set()
    for (title,) in db.execute("SELECT title FROM courses"):
        if " " + normalize(title) + " " in text:
            found.add(title)
    return found


def summary_request(text):
    text = normalize(text)
    # Для таблицы каталога оставляем выбор инструмента модели.
    if "таблиц" in text and not re.search(
        r"\b(?:заказ\w*|покупк\w*|мо(?:и|их|им|ими) курс\w*|купленн\w* курс\w*)\b", text
    ):
        return False

    all_orders = any(w in text for w in ("всем", "все ", "моих курс", "моим курс", "моих заказ", "остальн"))
    return all_orders and ("сертификат" in text or "таблиц" in text or "сэкономил" in text)
