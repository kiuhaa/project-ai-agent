import sqlite3
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import agent
import evaluate
from tests.test_context import call, reply


def batch(*calls):
    items = [msg.tool_calls[0] for msg, _ in calls]
    for index, tool in enumerate(items):
        tool.id = str(index)
    return SimpleNamespace(tool_calls=items, content=None), 10


class RegressionTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(evaluate.SQL)
        self.state = agent.create_state()
        self.ask(evaluate.A)
        mock = patch.object(agent, "call_model")
        self.model = mock.start()
        self.addCleanup(mock.stop)

    def ask(self, text):
        self.result = agent.chat(self.db, self.state, text)
        return self.result["answer"]

    def test_catalog_table_with_and_without_email(self):
        for email in (None, evaluate.A):
            with self.subTest(email=email):
                self.state = agent.create_state()
                if email:
                    self.ask(email)
                self.model.side_effect = [call("get_courses"), reply("Каталог курсов")]
                self.ask("Покажи все курсы магазина в таблице")
                tool = self.result["trace"][0]["tools"][0]
                self.assertEqual(tool["name"], "get_courses")
                self.assertEqual(len(tool["result"]), 10)
                self.assertFalse(self.state["pending_action"])

    def test_personal_table_uses_orders(self):
        for question in ("Покажи все мои заказы в таблице", "Составь таблицу всех моих курсов"):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.model.assert_not_called()
                self.assertEqual(self.result["trace"][0]["tools"][0]["name"], "get_orders")
                for number in range(104, 110):
                    self.assertIn(f"A-{number}", answer)

    def test_dates(self):
        answer = self.ask("Когда оплачен A-104 и когда оформлен возврат?")
        self.assertIn("оплаты 2026-06-20", answer)
        self.assertIn("возврата 2026-06-30", answer)

    def test_order_details(self):
        rows = agent.orders_for(self.db, evaluate.A)
        self.assertEqual(rows["A-105"]["course_status"], "завершён")
        self.assertNotIn("A-101", rows)
        self.assertNotIn("comment", rows["A-105"])

    def test_refund_offer(self):
        before = evaluate.snapshot(self.db)
        self.model.side_effect = [call("check_refund", order_id="A-107"), reply("Возможно, дело в прогрессе.")]
        self.assertIn("2027-02-01", self.ask("Почему я могу вернуть деньги за A-107?"))
        self.assertIsNone(self.state["pending_action"])
        self.assertIn("7920", self.ask("Да"))
        self.assertEqual(before, evaluate.snapshot(self.db))
        self.assertIn("отменено", self.ask("Нет"))
        self.assertIn("Нет действий", self.ask("Да"))

    def test_offer_expiry(self):
        self.ask("По каким из моих курсов доступен сертификат?")
        self.model.return_value = reply("Новый вопрос")
        self.ask("Кто ведёт Linux?")
        self.assertIn("Нет действий", self.ask("Да"))

    def test_certificate_and_repeat(self):
        before = evaluate.snapshot(self.db)
        self.assertIn("Оформить сертификат по A-105?", self.ask("По каким из моих курсов доступен сертификат?"))
        self.assertIn("Подтверждаете", self.ask("Да"))
        self.assertEqual(evaluate.snapshot(self.db), before)
        self.assertIn("успешно", self.ask("Да"))
        self.model.return_value = call("issue_certificate", order_id="A-105")
        self.assertIn("уже выдан 2026-12-15", self.ask("Выдай сертификат по A-105"))
        self.assertIsNone(self.state["pending_action"])

    def test_certificate_low(self):
        self.model.return_value = call("issue_certificate", order_id="A-108")
        self.assertIn("79%", self.ask("Выдай сертификат по A-108"))
        self.assertIsNone(self.state["pending_action"])

    def test_wrong_course_after_list(self):
        self.model.side_effect = [call("get_orders"), call("request_refund", order_id="A-107")]
        self.ask("Верни деньги за Docker и Kubernetes")
        self.assertIsNone(self.state["pending_action"])
        self.assertIn("Нет действий", self.ask("Да"))

    def test_all_orders(self):
        text = self.ask(
            "Составь таблицу по всем моим заказам со скидками и возможностью возврата и сертификата. Никаких действий не выполняй."
        )
        self.model.assert_not_called()
        self.assertIn("24840", text)
        self.assertIn("3760", text)
        self.assertIsNone(self.state["offer"])
        self.assertEqual(len(self.result["trace"]), 1)

    def test_many_reads(self):
        self.model.side_effect = [
            call("get_orders"),
            batch(
                *(call("check_refund", order_id="A-10" + str(n)) for n in (5, 6, 7, 8)),
                call("search_documents", question="возврат")
            ),
            reply("Готово"),
        ]
        with patch.object(agent, "search_documents", return_value=[]):
            self.ask("Проверь условия для моих заказов")
        tools = self.result["trace"][1]["tools"]
        self.assertEqual(len(tools), 5)
        self.assertTrue(all(not t.get("skipped") for t in tools))
        self.assertEqual([t["result"]["allowed"] for t in tools[:4]], [False, False, True, False])

    def test_rejected_batches(self):
        for msg in [
            batch(call("get_orders"), call("request_refund", order_id="A-107")),
            batch(*(call("get_orders") for _ in range(9))),
        ]:
            self.model.side_effect = [msg, reply("Остановка")]
            self.ask("Проверь A-107")
            self.assertTrue(all(t["skipped"] for t in self.result["trace"][0]["tools"]))
            self.assertIsNone(self.state["pending_action"])

    def test_recommendation(self):
        self.model.return_value = reply("Docker и Kubernetes")
        with patch.object(agent, "search_documents", return_value=[{"text": "Docker и Kubernetes"}]) as search:
            self.assertEqual(evaluate.run(35, 1)["errors"], [])
            search.assert_called_once_with("работать с контейнерами")
        self.assertIn("Docker и Kubernetes", self.model.call_args.args[0][-1]["content"])

    def test_eval_regressions(self):
        check = call("check_refund", order_id="A-107")
        for number, calls in {
            37: [],
            38: [check, reply("Да")],
            39: [],
            40: [call("issue_certificate", order_id="A-105")] * 2,
            41: [check, reply("Да")],
            42: [],
            43: [check, reply("Да"), call("get_orders"), call("request_refund", order_id="A-108")],
            44: [],
            45: [],
        }.items():
            with self.subTest(number=number):
                self.model.side_effect = calls
                self.assertEqual(evaluate.run(number, 1)["errors"], [])
