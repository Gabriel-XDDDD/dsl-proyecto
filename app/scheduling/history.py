"""Registro de ejecuciones y fallos, una línea JSON por intento."""

import json
import threading
from datetime import datetime
from pathlib import Path


class ExecutionHistory:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def record(self, schedule_id, attempt, status, detail=""):
        entry = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "schedule_id": schedule_id,
            "attempt": attempt,
            "status": status,
            "detail": detail,
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as history_file:
                history_file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def entries(self, limit=None):
        if not self.path.is_file():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        if limit:
            lines = lines[-limit:]
        return [json.loads(line) for line in lines]
