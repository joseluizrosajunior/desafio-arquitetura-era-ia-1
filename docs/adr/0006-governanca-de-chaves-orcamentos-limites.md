# 0006. Governança de chaves, orçamentos e limites no gateway

- Status: aceita
- Data: 2026-12-11
- Nível: solução

## Contexto

Na v1, as chaves dos providers vivem no ambiente da aplicação e não há
nenhum limite: uma feature com bug, um cliente abusivo ou um relatório
repetido queimam tokens sem teto — inclusive depois do 504 da borda,
quando a aplicação continua trabalhando sem ninguém esperando a
resposta. A política corporativa (ADR-0001) pede orçamento e limite
por chave, aplicados num lugar só.

## Opções consideradas

1. Limites na aplicação (contador próprio por feature).
2. Limites no gateway, com chaves virtuais por consumidor, orçamento
   em dinheiro e limite de requisições, guardados no banco do gateway.
3. Sem limite, só observando a fatura.

## Decisão

A opção 2. O gateway (ADR-0002) é o ponto de governança:

- **Credenciais:** as chaves dos providers vivem só no ambiente do
  serviço `gateway`. A aplicação usa uma chave do próprio gateway
  (`GATEWAY_API_KEY`, hoje a chave-mestra do LiteLLM definida em
  `LITELLM_MASTER_KEY`); nenhum nome de chave de provider aparece em
  `app/` nem no ambiente do serviço `app`.
- **Orçamento:** chaves virtuais com `max_budget` em dinheiro. Para o
  orçamento funcionar, os preços dos modelos simulados estão declarados
  em `gateway/config.yaml` (`input_cost_per_token` /
  `output_cost_per_token`, conforme o README do provider) — sem isso o
  gateway calcula custo zero e o orçamento nunca estoura.
- **Limite de requisições:** chaves virtuais com `rpm_limit`.
- **Recusa antes do provider:** uma requisição fora do orçamento ou do
  limite é recusada pelo gateway e não gera chamada no provider — o
  número de registros em `/admin/calls` não aumenta.
- **Criação sem passo manual:** as chaves de demonstração são criadas
  pela API do gateway pelo script `gateway/scripts/governanca.sh`, que
  também as apaga no fim. O banco do gateway (`gateway-db`, ADR-0002)
  guarda chaves e gasto.

## Consequências

- O custo de cada consumidor nasce limitado e auditável no gateway,
  não descoberto na fatura do provider.
- O gateway e seu banco viram peças críticas de governança: sem eles,
  não há chamada a modelo — que é o comportamento desejado pela
  política corporativa.
- A chave da aplicação é hoje a chave-mestra; num ambiente com vários
  serviços, cada um receberia a própria chave virtual com orçamento
  próprio, criada pelo mesmo mecanismo do roteiro.

## Evidência

- Roteiro de governança do README, executável com
  `bash gateway/scripts/governanca.sh`: uma chave com orçamento de
  US$ 0,0001 é recusada depois de consumir, e uma chave com
  `rpm_limit: 1` é recusada na segunda chamada imediata, nos dois
  casos sem aumentar `/admin/calls`.
- `compose.yaml`: o serviço `app` recebe só `GATEWAY_BASE_URL`,
  `GATEWAY_API_KEY` e `GATEWAY_TIMEOUT_SECONDS`; `env_file: .env` só
  nos serviços `provider-fake` e `gateway`.
