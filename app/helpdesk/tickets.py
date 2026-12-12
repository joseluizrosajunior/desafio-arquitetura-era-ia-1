import json
import os
from datetime import date, datetime

# O arquivo de tickets é montado no container em /data (ver compose.yaml).
TICKETS_FILE = os.environ.get("TICKETS_FILE", "/data/tickets.jsonl")


def in_period(start: date, end: date) -> list[dict]:
    selected = []
    with open(TICKETS_FILE, encoding="utf-8") as file:
        for line in file:
            ticket = json.loads(line)
            day = datetime.fromisoformat(ticket["created_at"]).date()
            if start <= day <= end:
                selected.append(ticket)
    return selected
