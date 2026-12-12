"""Tarefas assíncronas do relatório de temas (F3).

O relatório do mês inteiro leva minutos (34 lotes sequenciais), então
ele não pode morar numa requisição HTTP síncrona atrás de uma borda com
30 s de paciência. O pedido é aceito na hora (202), o trabalho roda
numa thread do próprio processo e o cliente consulta o estado até o
resultado ficar pronto (Asynchronous Request-Reply, ver ADR-0004).

Sem fila nem worker externos: o enunciado não pede sobreviver a um
reinício com tarefas em andamento, e cada serviço a mais no compose
teria de ser justificado por um requisito. O estado é em memória,
guardado por um lock; se a aplicação reiniciar, as tarefas somem e o
painel pede o relatório de novo.
"""

import threading
import uuid

from . import report
from .ports import Gateway, GatewayUnavailable, TicketSource
from .schemas import PeriodInput, TopicsReport


class ReportJob:
    def __init__(self, period: PeriodInput):
        self.period = period
        self.state = "pending"  # pending | running | done | failed
        self.processed = 0
        self.total = 0
        self.result: TopicsReport | None = None
        self.reason: str | None = None

    def status_body(self) -> dict:
        body: dict = {"state": self.state}
        if self.state in ("pending", "running"):
            body["progress"] = f"{self.processed}/{self.total}" if self.total else "0/0"
        if self.state == "failed":
            body["reason"] = self.reason or "O relatório não pôde ser gerado."
        return body


_jobs: dict[str, ReportJob] = {}
_lock = threading.Lock()


def create_job(period: PeriodInput, gateway: Gateway,
               ticket_source: TicketSource) -> str:
    job_id = uuid.uuid4().hex[:12]
    job = ReportJob(period)
    with _lock:
        _jobs[job_id] = job
    thread = threading.Thread(
        target=_run, args=(job, gateway, ticket_source), daemon=True,
        name=f"report-{job_id}")
    thread.start()
    return job_id


def get_job(job_id: str) -> ReportJob | None:
    with _lock:
        return _jobs.get(job_id)


def _run(job: ReportJob, gateway: Gateway, ticket_source: TicketSource) -> None:
    job.state = "running"
    try:
        selected = ticket_source.in_period(job.period.start, job.period.end)
        job.total = len(selected)

        def on_batch(processed: int, total: int) -> None:
            job.processed = processed

        job.result = report.aggregate(
            job.period.start, job.period.end, selected, gateway,
            on_batch=on_batch)
        job.processed = job.total
        job.state = "done"
    except GatewayUnavailable as exc:
        # Falha no primeiro lote que não responde: encerra como failed
        # com o motivo, em vez de seguir tentando os lotes seguintes.
        job.state = "failed"
        job.reason = str(exc)
    except Exception as exc:  # qualquer outra falha também vira failed
        job.state = "failed"
        job.reason = f"O relatório não pôde ser gerado: {exc}"
