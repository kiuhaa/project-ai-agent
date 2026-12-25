"""Локальный журнал Streamlit. Один файл на чат, одна строка на реплику."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

DIRECTORY = Path(__file__).resolve().parent / "results" / "manual"


def new_log():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    return DIRECTORY / f"chat-{stamp}-{uuid4().hex}.jsonl"


def append_turn(path, turn, number):
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "chat_id": path.stem,
        "turn": number,
        "question": turn["question"],
        "answer": turn["answer"],
        "status": turn.get("status", "ok"),
        "tokens": turn["tokens"],
        "time": turn["time"],
        "trace": turn["trace"],
    }
    key = os.getenv("DEEPSEEK_API_KEY")

    def redact(value):
        if isinstance(value, str) and key:
            return value.replace(key, "[ключ скрыт]")
        if isinstance(value, dict):
            return {k: redact(v) for k, v in value.items()}
        if isinstance(value, (tuple, list)):
            return [redact(v) for v in value]
        return value

    line = json.dumps(redact(record), ensure_ascii=False, allow_nan=False)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(line + "\n")
