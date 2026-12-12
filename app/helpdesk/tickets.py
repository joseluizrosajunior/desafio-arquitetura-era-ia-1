import json
import os
from datetime import date, datetime

from .ports import TicketSource

# O arquivo de tickets é montado no container em /data (ver compose.yaml).
DEFAULT_TICKETS_FILE = "/data/tickets.jsonl"


class JsonlTicketSource(TicketSource):
    """Lê os tickets de ``data/tickets.jsonl``, um JSON por linha."""

    def __init__(self, path: str | None = None):
        self._path = path or os.environ.get("TICKETS_FILE", DEFAULT_TICKETS_FILE)

    def in_period(self, start: date, end: date) -> list[dict]:
        selected = []
        with open(self._path, encoding="utf-8") as file:
            for line in file:
                ticket = json.loads(line)
                day = datetime.fromisoformat(ticket["created_at"]).date()
                if start <= day <= end:
                    selected.append(ticket)
        return selected
