"""Локальные тесты памяти и выбора заказа. Запросы к API заменены примерами."""
import json
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import agent


def call(name, **args):
    function = SimpleNamespace(name=name, arguments=json.dumps(args))
    tool = SimpleNamespace(id="test", function=function)
    return SimpleNamespace(tool_calls=[tool], content=None), 10


def reply(text):
    return SimpleNamespace(tool_calls=[], content=text), 10


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        sql = Path(__file__).resolve().parents[1] / "shop" / "shop.sql"
        self.db.executescript(sql.read_text(encoding="utf-8-sig"))
        self.state = agent.create_state()
        self.ask("anna.belova@example.com")
        mock = patch.object(agent, "call_model")
        self.model = mock.start()
        self.addCleanup(mock.stop)

    def ask(self, text):
        return agent.chat(self.db, self.state, text)["answer"]

    def test_docker(self):
        self.model.side_effect = [call("get_orders"), call("request_refund", order_id="A-108"), reply("Истёк срок возврата")]
        self.assertIn("срок", self.ask("Хочу вернуть деньги за заказ Docker и Kubernetes"))
        self.assertIsNone(self.state["pending_action"])

    def test_two_orders(self):
        self.model.side_effect = [call("get_orders"), call("request_refund", order_id="A-105"),
                                  call("request_refund", order_id="A-104"), reply("Возврат уже оформлен")]
        answer = self.ask("Верни деньги за SQL с нуля")
        self.assertIn("A-104", answer)
        self.assertIn("A-105", answer)
        self.assertIsNone(self.state["pending_action"])
        self.assertIn("уже", self.ask("A-104"))

    def test_wrong_number(self):
        self.model.return_value = call("request_refund", order_id="A-107")
        self.ask("Хочу вернуть деньги за Docker и Kubernetes")
        self.assertIsNone(self.state["pending_action"])
        self.assertIn("Нет действий", self.ask("Да"))

    def test_followup(self):
        self.model.side_effect = [call("check_refund", order_id="A-107"),
                                  reply("Доступно 7920 рублей"), call("request_refund", order_id="A-107")]
        self.ask("Можно вернуть деньги за А-107?")
        self.assertIsNone(self.state["pending_action"])
        self.assertIn("7920", self.model.call_args.args[0][-1]["content"])
        answer = self.ask("Давайте вернем деньги")
        self.assertIn("LLM-инженерия", answer)
        self.assertIn("A-107", self.model.call_args.args[0][0]["content"])
        self.assertIn("отменено", self.ask("Нет"))
        self.assertIn("Нет действий", self.ask("Да"))
        self.assertEqual(agent.get_order_status(self.db, self.state["email"], "A-107")[3], "paid")

    def test_typo(self):
        self.model.side_effect = [call("get_orders"), call("get_order_status", order_id="A-106"),
                                  reply("Оплачен")]
        self.ask("Статус Разработак ИИ агетов")
        data = json.loads(self.model.call_args.args[0][-1]["content"])
        self.assertEqual(data["title"], "Разработка ИИ-агентов")
        self.assertEqual(data["amount"], 7120)

    def test_mismatch(self):
        self.model.return_value = call("request_refund", order_id="A-107")
        self.ask("Верни деньги за A-106")
        self.assertIsNone(self.state["pending_action"])

    def test_no_email(self):
        self.state = agent.create_state()
        self.model.return_value = call("get_orders")
        self.assertIn("email", self.ask("Мои заказы"))

    def test_catalog(self):
        self.state = agent.create_state()
        self.model.side_effect = [call("get_courses"), reply("Каталог")]
        self.ask("Какие есть курсы?")
        data = json.loads(self.model.call_args.args[0][-1]["content"])
        self.assertEqual(len(data), 10)
        self.assertNotIn("email", str(data))

    def test_certificate(self):
        self.model.return_value = call("issue_certificate", order_id="A-105")
        self.assertIn("SQL с нуля", self.ask("Выдай сертификат по A-105"))
        self.assertIn("успешно", self.ask("Да"))
        self.assertIn("Нет действий", self.ask("Да"))

    def test_limit(self):
        self.model.return_value = call("get_orders")
        self.assertIn("лимит", self.ask("Мои заказы"))
        self.assertEqual(self.model.call_count, 5)

    def test_owner(self):
        self.model.return_value = call("request_refund", order_id="A-101")
        self.ask("Верни деньги за A-101")
        self.assertIsNone(self.state["pending_action"])

    def test_confirmation(self):
        self.model.side_effect = [call("get_orders"), call("request_refund", order_id="A-107")]
        self.assertIn("7920", self.ask("Хочу вернуть деньги за LLM-инженерия"))
        sql = "SELECT status FROM orders WHERE id='A-107'"
        self.assertEqual(self.db.execute(sql).fetchone()[0], "paid")
        self.ask("Подтверждаю")
        self.assertEqual(self.db.execute(sql).fetchone()[0], "refunded")

    def test_history(self):
        self.model.return_value = SimpleNamespace(tool_calls=[], content="Ответ"), 10
        for i in range(5):
            self.ask(f"Вопрос {i}")
        self.ask("А кто ведёт этот курс?")
        messages = self.model.call_args.args[0]
        self.assertEqual(len(messages), 8)
        self.assertEqual(messages[1]["content"], "Вопрос 2")
        self.assertEqual(messages[-3]["content"], "Вопрос 4")
        self.assertNotIn("anna.belova@example.com", str(messages))
        self.assertEqual(agent.create_state()["history"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
