# 0005. Política de fallback: técnico sempre; modelo fraco só onde uma resposta pior é melhor que nenhuma

- Status: aceita
- Data: 2026-12-11
- Nível: solução

## Contexto

Na v1 não há timeout nem retry configurados: valem os padrões dos SDKs
(timeout de 600 s e 2 retries), incompatíveis com os 30 s de paciência
da borda. Com um provider fora do ar, metade do helpdesk para junto:
F1 e F4 dependem da OpenAI, F2 e F3 da Anthropic.

Os modelos `large` dos dois providers são equivalentes entre si — mesma
saída para a mesma entrada. Os `mini` são mais rápidos e baratos, e
piores em pelo menos uma tarefa. Antes de decidir onde aceitar um
fallback com modelo fraco, cada tarefa foi comparada nos dois tamanhos
(ver "Evidência" abaixo).

## Decisão geral: timeout, retry e fallback técnico

- **Timeout explícito:** 4 s por tentativa no gateway
  (`request_timeout` em `gateway/config.yaml`) e 15 s de teto total na
  aplicação (`GATEWAY_TIMEOUT_SECONDS` em
  `app/helpdesk/gateway_client.py`).
- **Retry limitado com backoff:** no gateway, `num_retries: 1` —
  **no máximo 2 tentativas por destino** (primário, fallback técnico
  e, onde houver, modelo fraco). O SDK na aplicação usa
  `max_retries=0` para os retries não se multiplicarem entre SDK,
  gateway e aplicação.
- **Fallback técnico para toda capacidade:** se o primário falhar, o
  gateway tenta o destino equivalente (`large`) no outro provider,
  declarado em `litellm_settings.fallbacks` de `gateway/config.yaml`.
  Com o primário em `error_500`, a feature responde com sucesso e
  `/admin/calls` mostra as tentativas no primário (no máximo 2)
  seguidas do sucesso no outro provider.
- **Erro no meio do stream não tem fallback:** depois que trechos já
  foram entregues ao cliente, trocar de modelo no meio produziria um
  texto costurado de duas gerações. A F2 encerra o stream com
  `event: error` (ver ADR-0004).

## Evidência: o que o modelo fraco devolve em cada tarefa

Comparando as saídas dos modelos `large` e `mini` nas quatro tarefas:

- **`classify`: saída idêntica.** Categoria e prioridade são as mesmas
  nos dois tamanhos, para a mesma entrada.
- **`topics`: saída idêntica.** Os temas, contagens e exemplos são os
  mesmos nos dois tamanhos.
- **`suggest`: texto mais curto, mas coerente.** O `mini` gera uma
  sugestão de ~1.000 caracteres contra ~2.400 do `large`, com a mesma
  abertura e o mesmo fechamento — menos completa, ainda utilizável por
  um humano que lê e edita.
- **`extract`: saída errada, de forma determinística.** O `mini` pega o
  **primeiro número de seis dígitos do texto** — que pode ser o número
  da nota fiscal, não o do pedido — e **não identifica o produto**
  (`product: null`). Exemplo: num ticket que cita a nota fiscal 530720
  antes do pedido #605065, o `mini` devolve `order_number: "#530720"`.

## Decisão por feature: fallback com modelo fraco

A pergunta não é "o gateway consegue fazer fallback?", é "uma resposta
pior é melhor que nenhuma resposta, para quem consome esta feature?".

### F1 — classificação: aceita o modelo fraco

A saída do `mini` é idêntica à do `large` nesta tarefa. Sem nenhum
`large` disponível, a F1 responde com sucesso via `gpt-fake-mini`
(cadeia: `classify` → `classify-fallback` → `classify-mini`).

### F2 — sugestão de resposta: aceita o modelo fraco

Há um humano no circuito: o atendente lê, edita e só então envia. Uma
sugestão mais curta é melhor que nenhuma sugestão e uma tela parada.
Sem nenhum `large`, a F2 faz streaming a partir do `claude-fake-mini`
(cadeia: `suggest` → `suggest-fallback` → `suggest-mini`).

### F3 — relatório de temas: aceita o modelo fraco

A saída do `mini` é idêntica à do `large` nesta tarefa, e o relatório
é assíncrono: o custo de esperar é baixo, mas o de não ter relatório
também não compra nada. Sem nenhum `large`, o relatório é gerado com
`claude-fake-mini` (cadeia: `topics` → `topics-fallback` →
`topics-mini`) e termina com sucesso, com `total_tickets` correto.

### F4 — extração: NÃO aceita o modelo fraco

A F4 alimenta uma automação de troca e devolução **sem revisão
humana**, e o `mini` devolve um número de pedido errado (o da nota
fiscal) com `product: null`. Um campo errado gera uma troca errada,
que custa frete, estoque e cliente. Para esta feature, nenhuma
resposta é melhor que uma resposta errada: sem nenhum `large`
disponível, a F4 responde **502 com erro explícito** (cadeia só com
fallback técnico: `extract` → `extract-fallback`, sem entrada fraca
em `gateway/config.yaml`).

## Consequências

- Com os dois modelos `large` em `error_500`, o comportamento é o da
  tabela de fallback do README: F1, F2 e F3 respondem via `mini`; F4
  falha explicitamente com 502.
- O número máximo de tentativas por destino é 2, declarado no README e
  conferível em `/admin/calls`.

## Evidência

- `gateway/config.yaml`: `request_timeout: 4`, `num_retries: 1` e
  `fallbacks` por capacidade, sem entrada fraca para `extract`.
- `app/helpdesk/gateway_client.py`: timeout total de 15 s,
  `max_retries=0` no SDK, erro traduzido para `GatewayUnavailable`.
- Tabela de fallback do README, feature a feature.
