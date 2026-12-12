"""Testes de caracterização do helpdesk (main).

Na main, F2 virou streaming e F3 virou assíncrono (ver ADR-0004);
os testes de F2 e F3 abaixo foram atualizados para o novo contrato.
Nas tags v1-coupled e v2-decoupled, esta mesma suíte é a versão
síncrona original — idêntica nas duas tags — e continua sendo o
registro do comportamento antigo.

Exercitam as 4 features pela API HTTP (via borda, localhost:8000) e fixam
o corpo das respostas observadas na aplicação recebida — campos e valores,
não só o status HTTP.

Rodar com o compose no ar (ver README, seção "Como rodar"):

    pytest tests/characterization -q

O provider simulado é determinístico: a mesma entrada no mesmo modelo
`large` gera sempre a mesma saída. Por isso os valores abaixo são exatos.
Antes da suíte, os modos de falha do provider são resetados
(POST /admin/reset), para que nenhum teste herde um provider derrubado.
"""

import os

import httpx
import pytest

BASE_URL = os.environ.get("HELPDESK_BASE_URL", "http://localhost:8000")
ADMIN_URL = os.environ.get("PROVIDER_ADMIN_URL", "http://localhost:8090")


@pytest.fixture(scope="session", autouse=True)
def reset_provider():
    with httpx.Client(base_url=ADMIN_URL, timeout=10) as client:
        client.post("/admin/reset")
    yield
    with httpx.Client(base_url=ADMIN_URL, timeout=10) as client:
        client.post("/admin/reset")


@pytest.fixture(scope="module")
def api():
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        yield client


# ---------------------------------------------------------------- F1

def test_f1_classify_delivery_urgent(api):
    r = api.post("/tickets/classification", json={
        "ticket_id": "TK-00042",
        "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente",
    })
    assert r.status_code == 200
    assert r.json() == {
        "ticket_id": "TK-00042",
        "category": "delivery",
        "priority": "high",
    }


def test_f1_classify_payment_duplicate(api):
    r = api.post("/tickets/classification", json={
        "ticket_id": "TK-00043",
        "text": "Fui cobrado duas vezes no cartão, quero o estorno",
    })
    assert r.status_code == 200
    assert r.json() == {
        "ticket_id": "TK-00043",
        "category": "payment",
        "priority": "high",
    }


def test_f1_classify_defect_medium(api):
    r = api.post("/tickets/classification", json={
        "ticket_id": "TK-00044",
        "text": "O produto veio quebrado na caixa, pedido #605065",
    })
    assert r.status_code == 200
    assert r.json() == {
        "ticket_id": "TK-00044",
        "category": "product_defect",
        "priority": "medium",
    }


def test_f1_empty_text_is_rejected(api):
    r = api.post("/tickets/classification", json={"ticket_id": "TK-00045", "text": ""})
    assert r.status_code == 422


def test_f1_missing_ticket_id_is_rejected(api):
    r = api.post("/tickets/classification", json={"text": "Meu pedido não chegou"})
    assert r.status_code == 422


# ---------------------------------------------------------------- F2

def test_f2_suggest_delivery_streaming(api):
    # Main: F2 é streaming SSE. O texto reconstruído dos chunks é a mesma
    # sugestão do contrato síncrono; o stream termina com event: end.
    import json as _json

    chunks = []
    ended = False
    with api.stream("POST", "/tickets/reply-suggestion", json={
        "ticket_id": "TK-00042",
        "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente",
    }) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        event = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                event = line[len("event: "):]
            elif line.startswith("data: "):
                data = _json.loads(line[len("data: "):])
                if event == "end":
                    assert data == {"ticket_id": "TK-00042"}
                    ended = True
                elif event == "error":
                    raise AssertionError(f"stream terminou em erro: {data}")
                else:
                    chunks.append(data["chunk"])
    assert ended
    suggestion = "".join(chunks)
    assert suggestion.startswith(
        "Olá! Sinto muito pelo transtorno com a entrega do seu pedido.")
    assert suggestion.endswith(
        "Fico à disposição para qualquer outra dúvida. Um abraço, equipe de atendimento.")
    assert len(suggestion) > 2000


def test_f2_empty_text_is_rejected(api):
    r = api.post("/tickets/reply-suggestion", json={"ticket_id": "TK-00045", "text": ""})
    assert r.status_code == 422


# ---------------------------------------------------------------- F3

EXPECTED_TOPICS_2026_08_01 = [
    {"topic": "Problema no rastreio", "count": 20,
     "examples": ["TK-00001", "TK-00007", "TK-00008"]},
    {"topic": "Pedido extraviado", "count": 15,
     "examples": ["TK-00005", "TK-00006", "TK-00009"]},
    {"topic": "Troca por tamanho", "count": 11,
     "examples": ["TK-00015", "TK-00039", "TK-00045"]},
    {"topic": "Arrependimento de compra", "count": 9,
     "examples": ["TK-00022", "TK-00034", "TK-00044"]},
    {"topic": "Estorno pendente", "count": 9,
     "examples": ["TK-00024", "TK-00033", "TK-00046"]},
    {"topic": "Outros assuntos", "count": 9,
     "examples": ["TK-00003", "TK-00011", "TK-00017"]},
    {"topic": "Pix não reconhecido", "count": 9,
     "examples": ["TK-00021", "TK-00023", "TK-00050"]},
    {"topic": "Problema com boleto", "count": 9,
     "examples": ["TK-00020", "TK-00027", "TK-00029"]},
    {"topic": "Atraso na entrega", "count": 8,
     "examples": ["TK-00010", "TK-00025", "TK-00028"]},
    {"topic": "Defeito de fabricação", "count": 8,
     "examples": ["TK-00035", "TK-00041", "TK-00071"]},
    {"topic": "Produto não liga", "count": 8,
     "examples": ["TK-00018", "TK-00030", "TK-00036"]},
    {"topic": "Cobrança duplicada", "count": 6,
     "examples": ["TK-00058", "TK-00099", "TK-00102"]},
    {"topic": "Produto danificado", "count": 6,
     "examples": ["TK-00002", "TK-00040", "TK-00048"]},
    {"topic": "Acesso à conta", "count": 5,
     "examples": ["TK-00012", "TK-00014", "TK-00072"]},
    {"topic": "Cupom de desconto", "count": 5,
     "examples": ["TK-00004", "TK-00107", "TK-00108"]},
]


def _request_report(api, start, end, timeout=120):
    """Main: F3 é assíncrono (202 + status + 303). Espera e devolve o corpo."""
    import time

    r = api.post("/reports/topics", json={"start": start, "end": end},
                 follow_redirects=False)
    assert r.status_code == 202, r.text
    location = r.headers["location"]
    assert location.startswith("/reports/topics/status/")
    assert r.headers["retry-after"]
    deadline = time.time() + timeout
    while True:
        s = api.get(location, follow_redirects=False)
        if s.status_code == 303:
            result = api.get(s.headers["location"], follow_redirects=False)
            assert result.status_code == 200, result.text
            return result.json()
        assert s.status_code == 200, s.text
        assert s.json()["state"] in ("pending", "running"), s.text
        assert time.time() < deadline, "relatório não terminou a tempo"
        time.sleep(2)


def test_f3_topics_single_day(api):
    body = _request_report(api, "2026-08-01", "2026-08-01")
    assert body == {
        "start": "2026-08-01",
        "end": "2026-08-01",
        "total_tickets": 137,
        "topics": EXPECTED_TOPICS_2026_08_01,
    }


def test_f3_empty_period(api):
    body = _request_report(api, "2026-09-01", "2026-09-01")
    assert body == {
        "start": "2026-09-01",
        "end": "2026-09-01",
        "total_tickets": 0,
        "topics": [],
    }


def test_f3_inverted_period_is_rejected(api):
    r = api.post("/reports/topics", json={"start": "2026-08-31", "end": "2026-08-01"})
    assert r.status_code == 422


def test_f3_invalid_date_is_rejected(api):
    r = api.post("/reports/topics", json={"start": "2026-13-01", "end": "2026-08-01"})
    assert r.status_code == 422


# ---------------------------------------------------------------- F4

def test_f4_extract_order_and_product(api):
    r = api.post("/tickets/extraction", json={
        "ticket_id": "TK-00046",
        "text": "O fone de ouvido bluetooth do pedido #605065 veio quebrado, quero trocar",
    })
    assert r.status_code == 200
    assert r.json() == {
        "ticket_id": "TK-00046",
        "order_number": "#605065",
        "product": "fone de ouvido bluetooth",
    }


def test_f4_extract_without_order(api):
    r = api.post("/tickets/extraction", json={
        "ticket_id": "TK-00047",
        "text": "Vocês têm loja física na minha cidade? Gostaria de saber os horários",
    })
    assert r.status_code == 200
    assert r.json() == {
        "ticket_id": "TK-00047",
        "order_number": None,
        "product": None,
    }


def test_f4_empty_text_is_rejected(api):
    r = api.post("/tickets/extraction", json={"ticket_id": "TK-00045", "text": ""})
    assert r.status_code == 422


# ---------------------------------------------------------------- saúde

def test_health(api):
    r = api.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
