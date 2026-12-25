import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manual_log


class ManualLogTest(unittest.TestCase):
    def test_chat_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(manual_log, "DIRECTORY", Path(tmp)):
            first = manual_log.new_log()
            second = manual_log.new_log()
            self.assertNotEqual(first, second)
            turn = dict(question="Да", answer="Первая\nВторая", time=0, tokens=0, trace=[])
            manual_log.append_turn(first, turn, 1)
            manual_log.append_turn(first, turn, 2)
            manual_log.append_turn(second, turn, 1)
            rows = list(map(json.loads, first.read_text(encoding="utf-8").splitlines()))
            self.assertEqual([x["turn"] for x in rows], [1, 2])
            self.assertEqual(rows[1]["answer"], turn["answer"])
            self.assertEqual(json.loads(second.read_text(encoding="utf-8"))["turn"], 1)

    def test_key_hidden(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DEEPSEEK_API_KEY="dummy-secret"):
            path = Path(tmp) / "new" / "test.jsonl"
            turn = dict(question="dummy-secret", answer="OK", time=0, tokens=12,
                        trace=[{"tools": [{"result": "dummy-secret"}]}])
            manual_log.append_turn(path, turn, 1)
            self.assertNotIn("dummy-secret", path.read_text(encoding="utf-8"))
