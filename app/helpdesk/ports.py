"""Portas (abstrações) do helpdesk.

A aplicação depende destas abstrações, nunca dos detalhes de um
provider: quem decide o modelo físico é o gateway (ver ADR-0002 e
ADR-0003). Uma classe é abstrata quando herda de ``typing.Protocol``
— é o que a métrica de acoplamento conta em A.
"""

from datetime import date
from typing import Iterator, Protocol


class GatewayUnavailable(Exception):
    """O gateway não conseguiu resposta de nenhum destino da capacidade.

    É o erro explícito que as features síncronas devolvem (502) e que
    encerra um relatório assíncrono como ``failed``, em vez de deixar a
    requisição pendurada até o 504 da borda.
    """


class Gateway(Protocol):
    """Um gateway de modelos, endereçado por capacidade lógica."""

    def complete(self, capability: str, task: str, content: str,
                 max_tokens: int = 2000) -> str:
        """Chama a capacidade e devolve a resposta completa.

        Levanta ``GatewayUnavailable`` se nenhum destino responder.
        """
        ...

    def stream(self, capability: str, task: str, content: str,
               max_tokens: int = 2000) -> Iterator[str]:
        """Chama a capacidade e devolve a resposta em trechos, na ordem.

        Levanta ``GatewayUnavailable`` se a geração falhar — inclusive
        no meio do stream, depois de trechos já entregues.
        """
        ...


class TicketSource(Protocol):
    """A fonte de tickets do período (hoje, o JSONL montado em /data)."""

    def in_period(self, start: date, end: date) -> list[dict]:
        """Devolve os tickets com ``created_at`` entre start e end."""
        ...
