import json
from datetime import date

from fastapi import HTTPException

from .ports import Gateway, TicketSource
from .schemas import PeriodInput, Topic, TopicsReport

# Capacidade lógica no gateway (ver gateway/config.yaml e README,
# "Tabela de capacidades"). Nenhum nome físico de modelo aqui.
CAPABILITY = "topics"

# O mês inteiro não cabe numa chamada: processa em lotes de 150 tickets
# (janela de contexto de 8.000 tokens do modelo).
TICKETS_PER_CALL = 150


def topics(period: PeriodInput, gateway: Gateway,
           ticket_source: TicketSource) -> TopicsReport:
    if period.start > period.end:
        raise HTTPException(status_code=422, detail="A data inicial é posterior à data final")
    selected = ticket_source.in_period(period.start, period.end)
    return aggregate(period.start, period.end, selected, gateway)


def aggregate(start: date, end: date, selected: list[dict],
              gateway: Gateway, on_batch=None) -> TopicsReport:
    """Processa os tickets em lotes, um depois do outro, e agrega os temas.

    ``on_batch(processed, total)`` é chamado ao fim de cada lote (usado
    pela execução assíncrona para reportar progresso). Se um lote falhar,
    a exceção sobe na hora — quem chama encerra a tarefa como ``failed``
    em vez de continuar queimando chamadas nos lotes seguintes.
    """
    totals: dict[str, dict] = {}
    for first in range(0, len(selected), TICKETS_PER_CALL):
        batch = selected[first:first + TICKETS_PER_CALL]
        content = "\n".join(f"[{t['id']}] {t['text']}" for t in batch)
        answer = json.loads(gateway.complete(CAPABILITY, "topics", content))
        for item in answer["topics"]:
            current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
            current["count"] += item["count"]
            current["examples"] = (current["examples"] + item["examples"])[:3]
        if on_batch is not None:
            on_batch(min(first + TICKETS_PER_CALL, len(selected)), len(selected))
    items = [Topic(topic=name, **data) for name, data in totals.items()]
    items.sort(key=lambda t: (-t.count, t.topic))
    return TopicsReport(start=start, end=end, total_tickets=len(selected), topics=items)

