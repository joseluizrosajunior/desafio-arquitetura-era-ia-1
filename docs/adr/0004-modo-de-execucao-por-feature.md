# 0004. Modo de execução por feature: F1 e F4 síncronos, F2 streaming, F3 assíncrono

- Status: aceita
- Data: 2026-12-11
- Nível: solução

## Contexto

Uma chamada a LLM demora segundos, custa por token, chega aos poucos e
prende conexões. A pergunta certa não é "qual modo adotar", é "qual
para cada caso de uso". A árvore de decisão usada em cada feature:
**alguém está esperando agora?** **cabe no orçamento de latência?**
**é consumível aos poucos?**

Restrições do ambiente: a borda encerra com 504 qualquer requisição
que passar 30 s sem enviar nenhum byte; o modelo `large` leva 800 ms
até o primeiro token e gera a 40 tokens/s; o `mini`, 300 ms e
150 tokens/s. Nenhuma requisição pode terminar em 504 da borda.

## F1 — Classificar ticket: síncrono

- Características do contrato: roda na abertura do ticket, com o
  cliente esperando a confirmação na tela. Saída curta, de valores
  fixos (`category`, `priority`).
- Alguém está esperando agora? **Sim.** Cabe no orçamento de latência?
  **Sim:** a saída tem poucos tokens; o resultado completo chega em
  até 3 s no modo normal. É consumível aos poucos? **Não** — metade
  de um JSON de dois campos não serve para ninguém.
- Decisão: **síncrono**, resultado completo no corpo da resposta.
  Timeout explícito de 15 s na aplicação; com o provider primário
  travado, responde com sucesso via fallback ou com erro explícito
  (502) em até 15 s — nunca 504 da borda.

## F2 — Sugerir resposta: streaming (SSE)

- Características do contrato: o atendente está olhando a tela e
  começa a ler e editar assim que o texto aparece. Saída longa
  (~2.400 caracteres, ~600 tokens no modelo `large`).
- Alguém está esperando agora? **Sim.** Cabe no orçamento de latência?
  **Não, inteiro:** a 40 tokens/s, o texto completo leva ~15 s — era
  exatamente a dor da v1, 15 s de tela parada. É consumível aos
  poucos? **Sim** — é um texto para ler e editar.
- Decisão: **streaming** com `Content-Type: text/event-stream`, um
  `data: {"chunk": "..."}` por trecho, `event: end` no fim e
  `event: error` se a geração falhar no meio (o status 200 já foi
  enviado). O primeiro trecho chega em até 1,5 s no modo normal
  (TTFT de 800 ms do `large`). O header `X-Accel-Buffering: no`
  impede a borda de acumular os trechos.
- Custo da escolha: a conexão continua aberta durante a geração;
  streaming muda a espera percebida, não libera a conexão. Para esta
  feature, é a troca certa.

## F3 — Relatório de temas: assíncrono (Asynchronous Request-Reply)

- Características do contrato: lê os tickets do período; o mês inteiro
  são 5.000 tickets, 34 lotes sequenciais de 150. Quem pede é um
  painel interno no navegador, que não expõe callback. Ninguém fica
  esperando olhando para ele.
- Alguém está esperando agora? **Não.** Cabe no orçamento de latência?
  **Não, nem perto:** o relatório do mês leva minutos — na v1 ele
  morria no 504 da borda aos 30 s e a aplicação continuava queimando
  tokens depois. É consumível aos poucos? **Não** — o relatório é um
  resultado agregado, só faz sentido completo.
- Decisão: **assíncrono**. `POST /reports/topics` responde
  `202 Accepted` com `Location` (URL de status) e `Retry-After` em até
  1 s, inclusive para o mês inteiro. A URL de status responde 200 com
  `pending`/`running` (com progresso) ou `failed` (com o motivo), e
  `303 See Other` para o resultado quando termina. Uma tarefa que não
  consegue terminar chega a `failed` em até 60 s: o primeiro lote que
  falha encerra a tarefa, sem seguir para os lotes seguintes.
- Custo da escolha: estado distribuído e peças a operar. Aqui o estado
  é em memória, numa thread do próprio processo (`app/helpdesk/jobs.py`),
  sem fila nem worker externos — sobreviver a reinício com tarefas em
  andamento está fora de escopo, e cada serviço a mais no compose
  precisaria de justificativa própria. Se a aplicação reiniciar, o
  painel pede o relatório de novo.

## F4 — Extrair dados do pedido: síncrono

- Características do contrato: alimenta uma automação de troca e
  devolução sem revisão humana. Saída curta (`order_number`,
  `product`). Um campo errado gera uma troca errada.
- Alguém está esperando agora? **A automação está** — ela precisa do
  resultado para seguir o fluxo. Cabe no orçamento de latência?
  **Sim**, como a F1. É consumível aos poucos? **Não.**
- Decisão: **síncrono**, com timeout explícito de 15 s e erro explícito
  (502) quando nenhum modelo `large` responde. Sem fallback com modelo
  fraco (ver ADR-0005): para esta feature, nenhuma resposta é melhor
  que uma resposta errada.

## Consequências

- Nenhuma requisição termina em 504 da borda: as síncronas têm teto de
  15 s, o streaming envia bytes continuamente e o assíncrono responde
  em até 1 s.
- A mudança de modo é uma evolução deliberada do contrato e acontece
  depois da tag `v2-decoupled`; os testes na `main` foram atualizados
  para o novo contrato, e a suíte nas tags continua sendo o registro
  do comportamento antigo.

## Evidência

- `app/helpdesk/main.py`: F1 e F4 síncronos com 502 explícito, F2 com
  `StreamingResponse` SSE, F3 com 202/303 e `app/helpdesk/jobs.py`.
- Fluxos e `curl` exatos na seção "Fluxos" do README.
