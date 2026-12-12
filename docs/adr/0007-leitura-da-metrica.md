# 0007. Ler a métrica de acoplamento com exceções declaradas, sem desenhar o código para a fórmula

- Status: aceita
- Data: 2026-12-11
- Nível: software

## Contexto

A métrica do módulo 02 (Ca, Ce, I, A, D por componente, com a régua
fixa do requisito 3) transforma "isso está acoplado demais" em número.
Mas a fórmula tem um ponto cego conhecido: componentes concretos que
quase nunca mudam caem na zona de dor (A < 0,5, I < 0,5, D ≥ 0,5) sem
serem um problema real. Um módulo-folha sem classes tem sempre A = 0,
I = 0 e D = 1,00, qualquer que seja o conteúdo.

As três medições (`metrics/results/`, CSV + gráfico A × I):

| componente | v1-coupled D | v2-decoupled D | main D |
|---|---|---|---|
| classification | 0,25 | 0,33 | 0,33 |
| config | 1,00 | — (dissolvido) | — |
| extraction | 0,25 | 0,33 | 0,33 |
| gateway_client | — | 0,50 | 0,50 |
| jobs | — | — | 0,25 |
| llm | 0,80 | — (removido) | — |
| main | 0,00 | 0,00 | 0,00 |
| ports | — | 0,00 | 0,33 |
| report | 0,20 | 0,25 | 0,33 |
| schemas | 1,00 | 1,00 | 1,00 |
| suggestion | 0,25 | 0,33 | 0,33 |
| tickets | 0,50 | 1,00 | 0,50 |

## Decisão

Ler a métrica como instrumento, não como juiz absoluto:

- **O que a métrica acertou:** na v1, `llm` (D = 0,80) e `config`
  (D = 1,00) estavam na zona de dor e eram exatamente onde moravam as
  dores do cenário. A refatoração (inversão de dependência para
  `ports.py`, cliente único em `gateway_client.py`, dissolução de
  `config.py` — ver `docs/refactoring-plan.md`) tirou os dois da
  equação. Na `main`, nenhum componente está na zona de dor, exceto a
  exceção declarada abaixo.
- **Exceção declarada — `schemas` (D = 1,00 nas três versões):**
  são os tipos de valor do domínio (entrada e saída das features).
  Componente concreto, folha (Ce = 0), sem classes abstratas e que
  quase nunca muda: ele só muda quando o contrato muda, e aí quem
  depende dele precisa mudar junto de qualquer forma. É estável por
  natureza, não um problema de acoplamento. Criar uma abstração para
  tipos de valor só para baixar o D seria desenhar o código em função
  da fórmula.
- **`tickets` não é exceção na main:** na v2 ele caiu para D = 1,00
  (folha concreta depois que `config` sumiu). Em vez de declará-lo
  exceção, a dependência foi invertida de verdade: `report` passou a
  depender da abstração `TicketSource` (em `ports.py`) e `tickets.py`
  virou o adaptador `JsonlTicketSource`. Resultado: `tickets` com
  Ce = 1, I = 0,50, D = 0,50 — fora da zona de dor, e `report` sem
  conhecer o formato do arquivo.
- **`gateway_client` com D = 0,50 não está na zona de dor** (I = 0,50
  não é < 0,5): é o único componente que chama o gateway, só `main.py`
  depende dele, e nenhum componente de feature o importa. Ele é
  concreto de propósito — adaptador é concreto; a abstração é
  `ports.Gateway`.
- **`main` com I = 1,00 e D = 0,00** é a raiz de composição: depender
  de tudo e ninguém depender dele é o desenho correto para esse papel.
- **O D das features piorou um pouco** (0,25 → 0,33) porque Ce caiu e
  I se aproximou de 0,5 sem A para compensar. O ganho não está nesse
  número isolado: está em nenhuma feature depender mais de concreto de
  provider. A métrica aponta onde olhar; a explicação de por que a
  estrutura ficou melhor está no plano de refatoração e neste ADR.

O componente que chama o gateway e os componentes das features **não**
entram na lista de exceções — a única exceção declarada é `schemas`.

## Consequências

- O critério de pronto da refatoração é verificável: rodar
  `metrics/measure.py` sobre qualquer checkout e conferir o CSV.
- Rodar o script da `main` sobre um checkout da `v1-coupled` reproduz
  `metrics/results/v1-coupled.csv`.

## Evidência

- `metrics/measure.py` (régua do requisito 3) e
  `metrics/results/{v1-coupled,v2-decoupled,main}.csv` + gráficos.
- `docs/refactoring-plan.md`: piloto, revisão e handoff.
