import sqlite3

TODAY = "2026-12-15"


def get_orders(conn, email):
    query = """
        SELECT
            o.id,
            c.title,
            o.amount,
            o.status,
            o.created_at,
            o.progress_pct
        FROM orders o
            INNER JOIN customers u 
                ON o.customer_id = u.id
            INNER JOIN courses c 
                ON o.course_id = c.id
        WHERE u.email = ? COLLATE NOCASE
        ORDER BY o.created_at DESC
    """

    cursor = conn.execute(query, (email,))
    return cursor.fetchall()


def get_order_status(conn, email, order_id):
    query = """
        SELECT
            o.id,
            c.title,
            o.amount,
            o.status,
            o.created_at,
            o.progress_pct,
            c.start_date
        FROM orders o
            INNER JOIN customers u 
                ON o.customer_id = u.id
            INNER JOIN courses c 
                ON o.course_id = c.id
        WHERE u.email = ? COLLATE NOCASE
          AND o.id = ?
    """

    cursor = conn.execute(query, (email, order_id))
    return cursor.fetchone()


def check_refund(conn, email, order_id):
    order = get_order_status(conn, email, order_id)

    if order is None:
        return False, "Заказ не найден"

    _, title, amount, status, created_at, progress, start_date = order

    if status == "refunded":
        return False, "Возврат уже оформлен"

    if status == "cancelled":
        return False, "Заказ отменён"

    if start_date > TODAY:
        return (
            True,
            f"Курс ещё не начался (старт {start_date}). Доступен полный возврат {amount} рублей независимо от даты оплаты.",
        )

    if created_at < "2026-12-01":
        return False, "Истёк срок возврата"

    if progress >= 30:
        return False, "Пройдено 30% курса или больше"

    return True, f"Оплата {created_at}, пройдено {progress}% (меньше 30%). Доступен возврат {amount} рублей."


def refund_order(conn, email, order_id, reason):
    with conn:
        conn.execute("BEGIN IMMEDIATE")

        allowed, message = check_refund(conn, email, order_id)

        if not allowed:
            return False, message

        order = get_order_status(conn, email, order_id)
        amount = order[2]

        conn.execute(
            """
            INSERT INTO refunds (order_id, amount, created_at, reason)
            VALUES (?, ?, ?, ?)
        """,
            (order_id, amount, TODAY, reason),
        )

        conn.execute(
            """
            UPDATE orders
            SET status = 'refunded'
            WHERE id = ?
        """,
            (order_id,),
        )

    return True, (f"Возврат {amount} рублей оформлен. " "Деньги поступят на карту в течение 5–10 рабочих дней.")


def check_certificate(conn, email, order_id):
    order = get_order_status(conn, email, order_id)

    if order is None:
        return False, "Заказ не найден"

    _, title, amount, status, created_at, progress, start_date = order

    if status != "paid":
        return False, "Сертификат доступен только для оплаченных заказов"

    certificate = conn.execute(
        """
        SELECT created_at
        FROM certificates
        WHERE order_id = ?
    """,
        (order_id,),
    ).fetchone()

    if certificate:
        return False, f"Сертификат уже выдан {certificate[0]}"

    if progress < 80:
        return False, f"Пройдено {progress}% курса. Необходимо минимум 80%"

    return True, "Сертификат доступен"


def issue_certificate(conn, email, order_id):
    with conn:
        conn.execute("BEGIN IMMEDIATE")

        allowed, reason = check_certificate(conn, email, order_id)
        if not allowed:
            return False, reason
        title = get_order_status(conn, email, order_id)[1]
        conn.execute(
            """
            INSERT INTO certificates (order_id, created_at)
            VALUES (?, ?)
        """,
            (order_id, TODAY),
        )

    return True, f"Сертификат по курсу «{title}» успешно выдан"
