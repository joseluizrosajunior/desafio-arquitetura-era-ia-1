"""Portas (abstrações) do helpdesk.

A aplicação depende destas abstrações, nunca dos detalhes de um
provider: quem decide o modelo físico é o gateway (ver ADR-0002 e
ADR-0003). Uma classe é abstrata quando herda de ``typing.Protocol``
— é o que a métrica de acoplamento conta em A.
"""

from typing import Iterator, Protocol


class Gateway(Protocol):
    """Um gateway de modelos, endereçado por capacidade lógica."""

    def complete(self, capability: str, task: str, content: str,
                 max_tokens: int = 2000) -> str:
        """Chama a capacidade e devolve a resposta completa."""
        ...

    def stream(self, capability: str, task: str, content: str,
               max_tokens: int = 2000) -> Iterator[str]:
        """Chama a capacidade e devolve a resposta em trechos, na ordem."""
        ...
