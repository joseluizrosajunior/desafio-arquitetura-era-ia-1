# Da integração frágil à arquitetura resiliente: IA em produção num helpdesk

## Visão geral

O helpdesk chama modelos de linguagem em quatro pontos do atendimento —
classificação, sugestão de resposta, relatório de temas e extração de
dados do pedido — e a aplicação não conhece nenhum provider: ela pede
**capacidades lógicas** (`classify`, `suggest`, `topics`, `extract`) a
um **AI Gateway self-hosted** (LiteLLM Proxy, serviço `gateway` no
compose), usando uma chave do próprio gateway. Quem decide o modelo
físico, guarda as credenciais dos providers, aplica orçamento e limite
por chave, faz retry com backoff e fallback é o gateway, com a
configuração versionada em `gateway/config.yaml`.

Quando um provider cai, o gateway tenta o destino equivalente
(`large`) no outro provider; se nenhum modelo `large` estiver
disponível, cada feature segue a política decidida no ADR-0005:
classificação, sugestão e relatório respondem com o modelo fraco
(`mini`), e a extração falha explicitamente com 502, porque o modelo
fraco erra o número do pedido e ela alimenta uma automação sem revisão
humana. Cada feature roda no modo que o seu contrato pede (ADR-0004):
F1 e F4 síncronos com timeout explícito, F2 em streaming SSE e F3
assíncrono com 202 + status + 303 — nenhuma requisição termina em 504
da borda.

## Diagnóstico da v1

As quatro dores do cenário, reproduzíveis contra a aplicação recebida
(tag `v1-coupled`, em que `app/` é exatamente o do repositório base).
Os comandos abaixo sobem o ambiente da v1 e exercitam as features pela
borda (`localhost:8000`). Os tempos e status descritos seguem do código
recebido e do perfil declarado do provider simulado (modelo `large`:
800 ms até o primeiro token, 40 tokens/s; borda com
`proxy_read_timeout 30s` em `edge/nginx.conf`).

> **Estado da validação:** o diagnóstico de causa foi feito por leitura
> do código de `app/`, de `edge/nginx.conf` e do perfil do provider, e
> a subida com Docker foi validada no CI nas duas tags e na `main`
> (seção "Validação", no fim deste README). Os comandos abaixo são os
> da reprodução das dores na v1.

Subida da v1:

```
git checkout v1-coupled
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
```

### Dor 1 — o relatório do mês morre no proxy (504) e continua queimando tokens

Comando:

```
time curl -si -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" \
  -d '{"start": "2026-08-01", "end": "2026-08-31"}'
curl -s "localhost:8090/admin/calls?last=50"
```

Observado (esperado pelo código e pelo perfil do provider): a borda
encerra a requisição com **504 depois de 30 s** sem nenhum byte. O mês
inteiro são 5.000 tickets em lotes de 150 — 34 chamadas sequenciais ao
modelo, cada uma da ordem de 5 s (800 ms de TTFT + a saída de temas a
40 tokens/s), total da ordem de **3 minutos**. Depois do 504, o
`/admin/calls` continua registrando chamadas `topics` por minutos: a
aplicação não cancela o trabalho, só o cliente desistiu. Quem paga os
tokens é a empresa, por um relatório que ninguém recebe.

Causa em `app/`: `report.py` processa os lotes um depois do outro,
dentro da requisição HTTP síncrona de `main.py`; `llm.py` não configura
timeout nem cancelamento. Não há modo assíncrono nem streaming para
manter a conexão viva.

### Dor 2 — a sugestão deixa o atendente esperando sem ver nada

Comando:

```
time curl -s -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

Observado: a resposta só chega inteira depois de **~16 s** (800 ms de
TTFT + ~600 tokens de saída a 40 tokens/s), sem nenhum trecho antes. O
atendente olha uma tela parada esse tempo todo, mesmo podendo começar
a ler e editar assim que o texto aparece.

Causa em `app/`: `suggestion.py` chama `llm.call_anthropic`, que usa a
API Messages sem streaming; `main.py` devolve o resultado completo no
corpo da resposta. A saída é longa e consumível aos poucos, mas o modo
de execução é síncrono.

### Dor 3 — um provider fora do ar para metade do helpdesk

Comandos:

```
curl -s -X POST localhost:8090/admin/failures -H "Content-Type: application/json" \
  -d '{"provider": "anthropic", "mode": "error_500"}'
curl -si -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido não chegou"}'
curl -s -X POST localhost:8090/admin/reset
```

Observado: com a Anthropic em `error_500`, **F2 e F3 param** (o erro do
SDK sobe como erro da API) enquanto F1 e F4 seguem; derrubando a
OpenAI, param F1 e F4. Com o modo `timeout`, a requisição fica
pendurada: os padrões dos SDKs (timeout de 600 s, 2 retries) não foram
pensados para os 30 s da borda, que devolve 504 muito antes.

Causa em `app/`: `config.py` fixa o provider de cada feature (F1/F4 na
OpenAI, F2/F3 na Anthropic) e `llm.py` tem um cliente de SDK por
provider, sem timeout, retry ou fallback configurados. Não há destino
equivalente para onde cair.

### Dor 4 — trocar o modelo exige mudar código e reconstruir

Comando (demonstração temporária, desfeita antes da tag `v1-coupled`):

```
grep -n "MODEL =" app/helpdesk/config.py
# editar CLASSIFICATION_MODEL em app/helpdesk/config.py e então:
docker compose up -d --build --wait
```

Observado: os nomes físicos dos modelos (`gpt-fake-large`,
`claude-fake-large`) estão escritos em `config.py` e importados no
carregamento dos módulos. Trocar um modelo exige editar código,
reconstruir a imagem da aplicação e reiniciá-la — um deploy para uma
mudança que deveria ser de configuração.

Causa em `app/`: `config.py` mistura credenciais dos providers, base
URLs e nomes físicos de modelos, e é importado por todas as features
(Ca = 6 na medição da v1). É o acoplamento que a métrica aponta
(D = 1,00) e que o gateway remove.

## Como rodar

Pré-requisitos: Docker e Docker Compose v2, Git, Python 3.12+ (para os
testes e a métrica, fora do compose).

Subir tudo (provider simulado, borda, gateway, banco do gateway e
aplicação) com um comando, sem passos manuais adicionais:

```
cp .env.example .env
# edite o .env e troque LITELLM_MASTER_KEY por uma chave gerada:
#   openssl rand -hex 32
docker compose up -d --build --wait
curl -s localhost:8000/health
```

A borda responde em `http://localhost:8000`, o provider simulado em
`http://localhost:8090` (administração em `/admin/calls`) e o gateway
em `http://localhost:4000`.

Testes de caracterização (exercitam as 4 features pela API HTTP e
fixam o corpo das respostas; na `main`, F2 em streaming e F3
assíncrono):

```
pip install -r tests/characterization/requirements.txt
pytest tests/characterization -q
```

Nas tags `v1-coupled` e `v2-decoupled`, a mesma suíte é a versão
síncrona original, idêntica nas duas
(`git diff v1-coupled v2-decoupled -- tests/characterization/` vazio).

Script de métrica de acoplamento (régua do requisito 3):

```
pip install -r metrics/requirements.txt
python3 metrics/measure.py app/helpdesk main
git worktree add /tmp/v1 v1-coupled
python3 metrics/measure.py /tmp/v1/app/helpdesk v1-coupled
git worktree add /tmp/v2 v2-decoupled
python3 metrics/measure.py /tmp/v2/app/helpdesk v2-decoupled
```

Cada medição grava `metrics/results/<nome>.csv` (cabeçalho exato
`component,ca,ce,i,a,d`) e `metrics/results/<nome>.png` (gráfico A × I
com a Main Sequence).

## Métrica

Leitura dos três gráficos (`metrics/results/v1-coupled.png`,
`v2-decoupled.png`, `main.png` e os CSVs ao lado):

- **v1-coupled:** `llm` (Ca 4, Ce 1, I 0,20, A 0,00, **D 0,80**) e
  `config` (Ca 6, Ce 0, I 0,00, A 0,00, **D 1,00**) estão na zona de
  dor — exatamente onde moram as dores do cenário: um cliente de SDK
  por provider e os nomes físicos/chaves importados por todo mundo.
  `schemas` também marca D 1,00 (ver exceção abaixo). As features têm
  D 0,20–0,25, mas dependem dos dois concretos problemáticos.
- **v2-decoupled:** `llm` e `config` somem. Nasce `ports` sobre a Main
  Sequence (A 1,00, I 0,00, D 0,00, Ca 5) e `gateway_client` como
  único componente que chama o gateway (I 0,50, D 0,50, fora da zona
  de dor). As features passam a depender da abstração: D 0,33 (report
  0,25). O D das features piorou um pouco em relação à v1 (0,25 →
  0,33) porque Ce caiu e I se aproximou de 0,5 sem A para compensar —
  o ganho está em nenhuma feature depender mais de concreto de
  provider, não nesse número isolado.
- **main:** entram `jobs` (D 0,25, a tarefa assíncrona do relatório) e
  a abstração `TicketSource` em `ports` (A 0,67, Ca 8, D 0,33), que
  tira `tickets` da zona de dor (D 1,00 na v2 → 0,50 na main) sem
  declará-lo exceção: `report` não conhece mais o formato do arquivo.
  **Nenhum componente está na zona de dor, exceto a exceção declarada.**

**Exceção declarada:** `schemas` (D 1,00 nas três versões) é estável
por natureza — são os tipos de valor do domínio, componente folha
(Ce 0) sem classes abstratas, que só muda quando o contrato muda. A
fórmula o marca; ele não é um problema real. O componente que chama o
gateway (`gateway_client`) e os componentes das features **não** são
exceção. A leitura completa está no ADR-0007 e o caminho (plano,
piloto com medição antes/depois, revisão e handoff) em
`docs/refactoring-plan.md`.

## Tabela de capacidades

Número máximo de tentativas por destino: **2** (1 tentativa + 1 retry
com backoff, no gateway), para primário, fallback técnico e modelo
fraco. Timeout por tentativa: 4 s no gateway; teto total visto pela
aplicação: 15 s.

| capacidade lógica | feature | modelo primário | fallback técnico | política com modelo fraco | máx. tentativas/destino |
|---|---|---|---|---|---|
| `classify` | F1 classificação | `gpt-fake-large` | `claude-fake-large` | aceita `gpt-fake-mini` (saída idêntica) | 2 |
| `suggest` | F2 sugestão | `claude-fake-large` | `gpt-fake-large` | aceita `claude-fake-mini` (texto mais curto, humano revisa) | 2 |
| `topics` | F3 relatório | `claude-fake-large` | `gpt-fake-large` | aceita `claude-fake-mini` (saída idêntica) | 2 |
| `extract` | F4 extração | `gpt-fake-large` | `claude-fake-large` | **não aceita** — falha com 502 (o mini erra o pedido) | 2 |

## Tabela de fallback

O que acontece com cada feature quando **não há nenhum modelo `large`
disponível** (os dois `large` em `error_500`), depois de esgotado o
fallback técnico. A decisão e a evidência estão no ADR-0005.

| feature | resposta sem modelo `large` | status |
|---|---|---|
| F1 classificação | sucesso via `gpt-fake-mini`, mesmo corpo (`category`, `priority`) | 200 |
| F2 sugestão | streaming via `claude-fake-mini`, texto mais curto, `event: end` no fim | 200 (SSE) |
| F3 relatório | tarefa termina com sucesso via `claude-fake-mini`, `total_tickets` correto | 202 → 303 → 200 |
| F4 extração | **erro explícito, sem extrair com o modelo fraco** | **502** |

Com o provider primário de uma capacidade em `error_500` (e o outro
provider saudável), todas as features respondem com sucesso pelo
fallback técnico, com no máximo 2 tentativas no primário visíveis em
`/admin/calls` antes do sucesso no outro provider. Com o primário da
F1 em `timeout`, a F1 responde com sucesso via fallback ou com erro
explícito em até 15 s. Erro no meio do stream da F2
(`midstream_error` no primário) chega como `event: error` dentro do
stream. Com os dois providers inteiros em `error_500`, um novo pedido
de relatório da F3 chega a `failed` com motivo em até 60 s. Nenhuma
dessas verificações produz 504 da borda.

## Fluxos

### F1 — Classificar ticket (síncrono, resultado em até 3 s)

```
curl -s -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200 {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}
```

### F2 — Sugerir resposta (streaming SSE, primeiro trecho em até 1,5 s)

```
curl -sN -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200, Content-Type: text/event-stream
# data: {"chunk": "Olá! Sinto muito pelo atraso"}
# data: {"chunk": " na entrega do seu pedido"}
# ...
# event: end
# data: {"ticket_id": "TK-00042"}
```

Se a geração falhar no meio, o stream termina com `event: error` e
`data: {"ticket_id": "TK-00042", "message": "A geração foi interrompida"}`.

### F3 — Relatório de temas (assíncrono, pedido aceito em até 1 s)

```
curl -si -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" \
  -d '{"start": "2026-08-01", "end": "2026-08-31"}'
# 202 Accepted
# Location: /reports/topics/status/<id>
# Retry-After: 5

curl -si localhost:8000/reports/topics/status/<id>
# 200 {"state": "running", "progress": "1800/5000"}
# ou, quando termina:
# 303 See Other
# Location: /reports/topics/<id>

curl -s localhost:8000/reports/topics/<id>
# 200 {"start": "2026-08-01", "end": "2026-08-31", "total_tickets": 5000,
#      "topics": [{"topic": "...", "count": 0, "examples": ["TK-..."]}]}
```

Se a tarefa não conseguir terminar, a URL de status responde
`200 {"state": "failed", "reason": "..."}` em até 60 s.

### F4 — Extrair dados do pedido (síncrono)

```
curl -s -X POST localhost:8000/tickets/extraction \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00046", "text": "O fone de ouvido bluetooth do pedido #605065 veio quebrado"}'
# 200 {"ticket_id": "TK-00046", "order_number": "#605065",
#      "product": "fone de ouvido bluetooth"}
```

Sem nenhum modelo `large` disponível, a F4 responde 502 com erro
explícito (ver "Tabela de fallback").

## Troca de modelo

Trocar o modelo físico por trás de uma capacidade é alterar **só**
`gateway/config.yaml` e reiniciar **só** o serviço `gateway`. Exemplo:
passar o primário da classificação de `gpt-fake-large` para
`claude-fake-large`:

1. Em `gateway/config.yaml`, na entrada `model_name: classify`, troque
   `litellm_params` para:

   ```yaml
       litellm_params:
         model: anthropic/claude-fake-large
         api_base: http://provider-fake:8090/anthropic
         api_key: os.environ/FAKE_ANTHROPIC_KEY
   ```

   (e ajuste `model_info` para os preços do novo modelo, se quiser o
   orçamento exato).

2. Reinicie só o gateway:

   ```
   docker compose restart gateway
   ```

3. A próxima classificação já usa o novo modelo — confira em
   `/admin/calls` (`provider: anthropic`, `model: claude-fake-large`,
   `task: classify`). A aplicação não foi reconstruída nem reiniciada:
   `docker compose ps` mostra o serviço `app` com o mesmo tempo de
   subida de antes da troca.

## Roteiro de governança

Pré-requisitos: compose no ar, `curl` e `jq` instalados. Da raiz do
repositório:

```
set -a; source .env; set +a
bash gateway/scripts/governanca.sh
```

O script, sem passo manual:

1. Reseta o provider e mostra a contagem inicial de `/admin/calls`.
2. Cria uma chave virtual com **orçamento** de US$ 0,0001
   (`POST /key/generate` com `max_budget`), chama a capacidade
   `classify` até o gasto registrado passar do orçamento e mostra a
   **recusa por orçamento** — com a contagem de `/admin/calls` igual
   antes e depois da requisição recusada (ela não chegou ao provider).
3. Cria uma chave virtual com **limite de requisições**
   (`rpm_limit: 1`), faz uma chamada que passa e uma segunda imediata,
   e mostra a **recusa por limite**, também sem aumentar
   `/admin/calls`.
4. Apaga as duas chaves.

Os preços por token declarados em `gateway/config.yaml` são o que faz
o orçamento estourar: sem eles, o gateway calcularia custo zero.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-politica-de-providers-e-gasto.md) | corporativa | Só providers aprovados, sempre atrás do gateway, com teto de gasto mensal repartido em orçamentos por chave. |
| [0002](docs/adr/0002-escolha-e-posicao-do-gateway.md) | solução | LiteLLM Proxy self-hosted como serviço `gateway`, entre a aplicação e os providers; `gateway-db` justificado pela governança. |
| [0003](docs/adr/0003-capacidades-logicas.md) | solução | Uma capacidade lógica por feature (`classify`, `suggest`, `topics`, `extract`) e o mapeamento para modelos físicos. |
| [0004](docs/adr/0004-modo-de-execucao-por-feature.md) | solução | F1 e F4 síncronos, F2 streaming SSE, F3 assíncrono 202 + status + 303 — uma seção por feature. |
| [0005](docs/adr/0005-politica-de-fallback.md) | solução | Timeout, retry (máx. 2 tentativas/destino) e fallback técnico sempre; modelo fraco aceito em F1/F2/F3 e recusado em F4, com evidência. |
| [0006](docs/adr/0006-governanca-de-chaves-orcamentos-limites.md) | solução | Chaves, orçamentos e limites no gateway; recusa antes de chegar ao provider. |
| [0007](docs/adr/0007-leitura-da-metrica.md) | software | Leitura das três medições, com `schemas` declarado estável por natureza como única exceção. |
| [0008](docs/adr/0008-estrutura-interna.md) | software | Portas e adaptadores, composição em `main.py`, relatório assíncrono em processo, sem fila externa. |

O plano de refatoração (componentes-alvo, estratégia, critério de
pronto, piloto com medição antes/depois, revisões e handoff) está em
`docs/refactoring-plan.md`.

## Validação

Validado sem Docker, neste ambiente: sintaxe de todo o código Python;
a métrica das três versões com o script da régua (conferida à mão na
v1); os modos de execução da `main` (F1 síncrono, F2 streaming com
erro no meio do stream, F3 assíncrono com 5.000 tickets e `failed`
com motivo, F4 com 502 explícito) exercitados via `TestClient` com um
gateway stub; e as proibições por `grep` (nenhum nome físico e nenhuma
chave de provider em `app/`).

Validado com Docker no CI (GitHub Actions, ambiente limpo a cada
execução): `docker compose up -d --build --wait` e
`curl -fsS localhost:8000/health` nas tags `v1-coupled` e
`v2-decoupled` e na `main`, com a suíte de caracterização verde nas
três versões — https://github.com/joseluizrosajunior/desafio-arquitetura-era-ia-1/actions/runs/48918114587

A validação no CI encontrou e corrigiu três problemas reais de
subida: o healthcheck do gateway batia em `GET /health` sem chave e
recebia 401 (agora usa `/health/liveliness`); os fallbacks estavam em
`litellm_settings`, onde o LiteLLM não os lê (agora em
`router_settings`); e os timeouts por destino não comportavam a saída
longa do modelo `large` em `topics` e na sugestão síncrona da v2.

Pendente de conferência manual: a reprodução das quatro dores uma a
uma na `v1-coupled` fora da suíte; os tempos pela borda (F1 ≤ 3 s, F2
primeiro trecho ≤ 1,5 s, F3 pedido ≤ 1 s e `failed` ≤ 60 s); fallback
e troca de modelo conferidos em `/admin/calls`; e o roteiro de
governança executado como descrito.
