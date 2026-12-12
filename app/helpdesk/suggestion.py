from typing import Iterator

from .ports import Gateway
from .schemas import ReplySuggestion, TicketInput

# Capacidade lógica no gateway (ver gateway/config.yaml e README,
# "Tabela de capacidades"). Nenhum nome físico de modelo aqui.
CAPABILITY = "suggest"


def suggest(ticket: TicketInput, gateway: Gateway) -> ReplySuggestion:
    """Sugestão completa, de uma vez (contrato da v2-decoupled)."""
    text = gateway.complete(CAPABILITY, "suggest", ticket.text)
    return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)


def suggest_stream(ticket: TicketInput, gateway: Gateway) -> Iterator[str]:
    """Sugestão em trechos, na ordem em que o modelo gera (main).

    O atendente começa a ler assim que o primeiro trecho chega, em vez
    de olhar uma tela parada até o texto inteiro ficar pronto. Se a
    geração falhar no meio, ``GatewayUnavailable`` sobe para quem
    monta o stream SSE virar o evento ``error``.
    """
    yield from gateway.stream(CAPABILITY, "suggest", ticket.text)
