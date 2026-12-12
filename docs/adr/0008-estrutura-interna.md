# 0008. Estrutura interna: portas e adaptadores, composição em main.py, assíncrono sem fila externa

- Status: aceita
- Data: 2026-12-11
- Nível: software

## Contexto

A refatoração precisava de uma estrutura em que as features não
conhecessem provider, formato de API nem credencial, e em que o
critério "o código que chama o gateway fica em um único componente"
fosse verificável. Ao mesmo tempo, a F3 assíncrona (ADR-0004) pedia
estado de tarefa sem transformar isso numa plataforma de filas.

## Opções consideradas

1. Camadas por feature, cada uma com seu cliente de provider (a v1).
2. Portas e adaptadores: abstrações em `ports.py`, um adaptador de
   gateway, features dependendo só das abstrações, composição num
   único lugar.
3. Fila externa + worker separado para o relatório (serviços a mais no
   compose).

## Decisão

A opção 2, sem a opção 3:

- **`ports.py`** guarda as abstrações: `Gateway` (complete/stream por
  capacidade lógica), `TicketSource` (tickets do período) e o erro
  `GatewayUnavailable`.
- **`gateway_client.py`** é o único adaptador que fala com modelo — e
  fala só com o gateway. **`tickets.py`** é o adaptador da fonte de
  tickets (`JsonlTicketSource`).
- **Features** (`classification`, `suggestion`, `extraction`,
  `report`) recebem as abstrações por injeção e não importam nenhum
  adaptador.
- **`main.py`** é a raiz de composição: constrói `GatewayClient` e
  `JsonlTicketSource` uma vez, injeta nas features e traduz
  `GatewayUnavailable` para 502 (síncronas) ou evento `error`
  (streaming). Só ele pode depender de `gateway_client`.
- **`jobs.py`** guarda o estado das tarefas do relatório em memória e
  roda o trabalho numa thread do processo. Sem fila nem worker
  externos: sobreviver a reinício está fora de escopo, e cada serviço
  a mais no compose teria de ser justificado por um requisito. O único
  serviço extra é o `gateway-db`, justificado no ADR-0002.

## Consequências

- Trocar o adaptador (outro gateway, outra fonte de tickets) não toca
  nas features.
- O estado das tarefas some num reinício da aplicação; o painel pede
  o relatório de novo. Aceito e registrado.
- A estrutura é legível na métrica: `ports` com A = 0,67 e Ca = 8 na
  main, features com D = 0,33 (ver ADR-0007).

## Evidência

- `app/helpdesk/ports.py`, `gateway_client.py`, `tickets.py`,
  `jobs.py`, `main.py`.
- `grep -rn "gateway_client" app/helpdesk/` só encontra `main.py`
  (e o próprio módulo).
