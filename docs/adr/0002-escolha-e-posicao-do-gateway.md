# 0002. Colocar um AI Gateway self-hosted (LiteLLM Proxy) entre a aplicação e os providers

- Status: aceita
- Data: 2026-12-11
- Nível: solução

## Contexto

Na v1, a aplicação depende de detalhes concretos e voláteis: dois
providers, dois formatos de API (Chat Completions e Messages), nomes
físicos de modelos em `config.py` e as chaves no ambiente do serviço
`app`. A métrica da v1 mostra o custo disso: `llm` com D = 0,80 e
`config` com D = 1,00, ambos na zona de dor, importados por todas as
features.

O gateway é a inversão de dependência aplicada à IA: a aplicação passa
a pedir uma capacidade, e quem decide o modelo físico é a
infraestrutura (ver ADR-0001 e ADR-0003).

## Opções consideradas

1. Manter os SDKs dos providers na aplicação, com uma fachada própria
   por provider (o `llm.py` da v1, arrumado).
2. Um gateway SaaS.
3. Um AI Gateway self-hosted como serviço do compose: LiteLLM Proxy
   (o visto no curso), com a configuração versionada em `gateway/`.
4. Escrever um proxy próprio.

## Decisão

A opção 3: **LiteLLM Proxy** (`ghcr.io/berriai/litellm:v1.102.1`),
rodando como serviço `gateway` no compose, na frente dos dois
providers. A aplicação fala com ele só pela API compatível com OpenAI,
com nomes lógicos e uma chave do próprio gateway; as chaves dos
providers vivem só no ambiente do serviço `gateway`.

Gateway SaaS (opção 2) foi descartado porque o ambiente precisa subir
inteiro localmente, sem depender de serviço externo. Proxy próprio
(opção 4) foi descartado porque chaves virtuais, orçamento, limite,
retry e fallback já existem no LiteLLM — escrever isso à mão é
superfície nova para justificar sem ganho.

**Banco do gateway.** Chaves virtuais com orçamento e limite precisam
de um banco para guardar chaves e gasto. Por isso o compose tem um
serviço a mais além de `provider-fake`, `edge`, `app` e `gateway`: o
`gateway-db` (Postgres 16), usado só pelo gateway via `DATABASE_URL`.
É o requisito de governança (ADR-0006) que justifica a peça. As chaves
de governança são criadas pela API do gateway por script
(`gateway/scripts/governanca.sh`), sem passo manual.

**Posição.** O gateway fica entre a aplicação e os providers, fora do
caminho da borda: o cliente entra pela borda (`edge` → `app`), e só a
aplicação chama o gateway (`app` → `gateway` → provider). A borda
continua com os mesmos 30 s de paciência; quem resolve as fricções é a
aplicação e o gateway, não a borda.

## Consequências

- Trocar modelo/provider é configuração do gateway + restart só dele.
- O LiteLLM não conhece o preço dos modelos simulados: sem declarar
  `input_cost_per_token`/`output_cost_per_token` em `gateway/config.yaml`
  ele calcula custo zero e nenhum orçamento estoura. Os preços estão
  declarados, conforme o README do provider.
- Retries em mais de um lugar se multiplicam: por isso o SDK na
  aplicação é configurado com `max_retries=0` e o retry mora só no
  gateway (ver ADR-0005).
- O gateway e seu banco são peças a operar: healthcheck no compose e
  `depends_on: service_healthy` para a aplicação não subir antes dele.

## Evidência

- `compose.yaml`: serviços `gateway` e `gateway-db`, com a configuração
  versionada em `gateway/config.yaml`.
- `app/helpdesk/gateway_client.py` é o único componente que chama o
  gateway; nenhum componente de feature o importa (ver ADR-0007).
- Troca de modelo e roteiro de governança no README, conferíveis em
  `/admin/calls`.
