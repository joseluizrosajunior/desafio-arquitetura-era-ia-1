from .ports import Gateway
from .schemas import ReplySuggestion, TicketInput

# Capacidade lógica no gateway (ver gateway/config.yaml e README,
# "Tabela de capacidades"). Nenhum nome físico de modelo aqui.
CAPABILITY = "suggest"


def suggest(ticket: TicketInput, gateway: Gateway) -> ReplySuggestion:
    text = gateway.complete(CAPABILITY, "suggest", ticket.text)
    return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)
