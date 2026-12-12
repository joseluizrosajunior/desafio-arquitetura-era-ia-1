import json
from typing import Iterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from . import classification, extraction, jobs, suggestion
from .gateway_client import GatewayClient
from .ports import GatewayUnavailable
from .schemas import Classification, OrderData, PeriodInput, TicketInput
from .tickets import JsonlTicketSource

app = FastAPI(title="Helpdesk")

# Raiz de composição: constrói o cliente do gateway e a fonte de
# tickets uma vez e os injeta nas features. É o único lugar que pode
# depender de GatewayClient.
gateway = GatewayClient()
ticket_source = JsonlTicketSource()

# Tempo que o cliente deve esperar antes de consultar o estado de um
# relatório assíncrono (header Retry-After do 202).
REPORT_RETRY_AFTER_SECONDS = 5


@app.get("/health")
def health():
    return {"status": "ok"}


# F1 — classificação: síncrono (cliente esperando na tela, saída curta).
@app.post("/tickets/classification")
def classify_ticket(ticket: TicketInput) -> Classification:
    try:
        return classification.classify(ticket, gateway)
    except GatewayUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# F2 — sugestão de resposta: streaming SSE (o atendente lê aos poucos).
@app.post("/tickets/reply-suggestion")
def suggest_reply(ticket: TicketInput) -> StreamingResponse:
    return StreamingResponse(
        _suggestion_events(ticket),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # Impede a borda (nginx) de acumular os trechos e entregar
            # tudo de uma vez no fim.
            "X-Accel-Buffering": "no",
        },
    )


def _suggestion_events(ticket: TicketInput) -> Iterator[str]:
    try:
        for chunk in suggestion.suggest_stream(ticket, gateway):
            yield f"data: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
    except GatewayUnavailable:
        # O status 200 já foi enviado: o erro vai dentro do stream.
        data = {"ticket_id": ticket.ticket_id,
                "message": "A geração foi interrompida"}
        yield f"event: error\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        return
    data = {"ticket_id": ticket.ticket_id}
    yield f"event: end\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# F4 — extração: síncrono (automação sem revisão humana; sem modelo
# fraco como fallback — ver ADR-0005).
@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    try:
        return extraction.extract(ticket, gateway)
    except GatewayUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# F3 — relatório de temas: assíncrono (Asynchronous Request-Reply).
@app.post("/reports/topics", status_code=202)
def request_topics_report(period: PeriodInput) -> JSONResponse:
    if period.start > period.end:
        raise HTTPException(status_code=422,
                            detail="A data inicial é posterior à data final")
    job_id = jobs.create_job(period, gateway, ticket_source)
    location = f"/reports/topics/status/{job_id}"
    return JSONResponse(
        status_code=202,
        content={"state": "pending", "status_url": location},
        headers={
            "Location": location,
            "Retry-After": str(REPORT_RETRY_AFTER_SECONDS),
        },
    )


@app.get("/reports/topics/status/{job_id}")
def topics_report_status(job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    if job.state == "done":
        return RedirectResponse(url=f"/reports/topics/{job_id}", status_code=303)
    return JSONResponse(status_code=200, content=job.status_body())


@app.get("/reports/topics/{job_id}")
def topics_report_result(job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    if job.state != "done":
        return JSONResponse(status_code=409, content=job.status_body())
    return job.result
