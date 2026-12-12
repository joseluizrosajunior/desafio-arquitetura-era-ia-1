import json

from fastapi import HTTPException

from .ports import Gateway
from .schemas import Classification, TicketInput

CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}

# Capacidade lógica no gateway (ver gateway/config.yaml e README,
# "Tabela de capacidades"). Nenhum nome físico de modelo aqui.
CAPABILITY = "classify"


def classify(ticket: TicketInput, gateway: Gateway) -> Classification:
    text = gateway.complete(CAPABILITY, "classify", ticket.text)
    data = json.loads(text)
    if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
        raise HTTPException(status_code=502, detail="Classificação fora dos valores permitidos")
    return Classification(ticket_id=ticket.ticket_id, **data)
