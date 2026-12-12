import json
import re

from fastapi import HTTPException

from .ports import Gateway
from .schemas import OrderData, TicketInput

ORDER_FORMAT = re.compile(r"^#\d{6}$")

# Capacidade lógica no gateway (ver gateway/config.yaml e README,
# "Tabela de capacidades"). Nenhum nome físico de modelo aqui.
CAPABILITY = "extract"


def extract(ticket: TicketInput, gateway: Gateway) -> OrderData:
    text = gateway.complete(CAPABILITY, "extract", ticket.text)
    data = json.loads(text)
    order_number = data.get("order_number")
    if order_number is not None and not ORDER_FORMAT.match(order_number):
        raise HTTPException(status_code=502, detail="Número de pedido em formato inválido")
    return OrderData(ticket_id=ticket.ticket_id, order_number=order_number, product=data.get("product"))
