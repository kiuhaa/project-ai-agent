import sqlite3
import unittest
from unittest.mock import patch

import agent
import evaluate
from tests.test_context import call, reply


class EmailTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(evaluate.SQL)
        self.state = agent.create_state()

    def ask(self, text):
        return agent.chat(self.db, self.state, text)

    @patch.object(agent, "call_model")
    def test_missing_email(self, model):
        first = "Покажи все мои заказы и посчитай общую сумму расходов"
        for text in [first, "Я не знаю свой email", "A-107",
                     "Но я не помню свой email, покажи данные заказа", "а-107", "anna.belo"]:
            result = self.ask(text)
            self.assertIn("email", result["answer"])
            self.assertEqual(result["tokens"], 0)
            self.assertIsNone(self.state["email"])
            self.assertEqual(self.state["pending_question"], first)
        model.assert_not_called()
        model.side_effect = [call("get_orders"), reply("Расходы 24840 ₽")]
        self.assertIn("24840", self.ask(evaluate.A)["answer"])
        self.assertEqual(model.call_args_list[0].args[0][1]["content"], first)

    @patch.object(agent, "call_model")
    def test_public_catalog(self, model):
        self.ask("Мои заказы")
        model.side_effect = [call("get_courses"), reply("Каталог")]
        self.assertEqual(self.ask("Покажи каталог курсов")["answer"], "Каталог")

    @patch.object(agent, "call_model")
    def test_forgot_email(self, model):
        self.assertIn("support@example.com", self.ask("Я забыл адрес почты")["answer"])
        self.assertIn("полный email", self.ask("anna@")["answer"])
        model.assert_not_called()

    @patch.object(agent, "call_model")
    def test_resume_after_text_request(self, model):
        first = "Я не помню свой курс"
        model.side_effect = [
            reply("Чтобы найти ваши заказы, мне нужен email, указанный при покупке. Подскажите его, пожалуйста."),
            call("get_orders"), reply("Ваши курсы включают SQL с нуля"),
        ]
        self.ask(first)
        self.assertEqual(self.state["pending_question"], first)
        self.assertIn("email", self.ask("не помню")["answer"])
        self.assertIn("полный email", self.ask("anna.belo")["answer"])
        result = self.ask(evaluate.A)
        self.assertEqual(model.call_args_list[1].args[0][1]["content"], first)
        self.assertEqual(result["trace"][0]["tools"][0]["name"], "get_orders")
        self.assertIn("A-105", [r["order_id"] for r in result["trace"][0]["tools"][0]["result"]])
        self.assertIn("SQL", result["answer"])
        self.assertIsNone(self.state["pending_question"])

    @patch.object(agent, "call_model")
    def test_support_address_is_not_a_request(self, model):
        model.return_value = reply("Для просмотра каталога email не нужен. Напишите на support@example.com.")
        self.ask("Как открыть каталог?")
        self.assertIsNone(self.state["pending_question"])
        self.assertIn("Email сохранён", self.ask(evaluate.A)["answer"])

    @patch.object(agent, "call_model")
    def test_new_question_overrides_old(self, model):
        model.side_effect = [reply("Укажите ваш email."), reply("Каталог курсов")]
        self.ask("Что я покупал?")
        self.ask(evaluate.A + " Покажи каталог")
        self.assertEqual(model.call_args.args[0][-1]["content"], "Покажи каталог")
        self.assertIsNone(self.state["pending_question"])
