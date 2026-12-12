# Plano de refatoração — da v1-coupled à v2-decoupled

## Ponto de partida (medido)

Medição da `v1-coupled` (`metrics/results/v1-coupled.csv`, gráfico
`metrics/results/v1-coupled.png`):

| componente | Ca | Ce | I | A | D | leitura |
|---|---|---|---|---|---|---|
| classification | 1 | 3 | 0,75 | 0,00 | 0,25 | depende dos concretos `config` e `llm` |
| config | 6 | 0 | 0,00 | 0,00 | 1,00 | **zona de dor** |
| extraction | 1 | 3 | 0,75 | 0,00 | 0,25 | depende dos concretos `config` e `llm` |
| llm | 4 | 1 | 0,20 | 0,00 | 0,80 | **zona de dor** |
| main | 0 | 5 | 1,00 | 0,00 | 0,00 | raiz de composição (I = 1 é esperado) |
| report | 1 | 4 | 0,80 | 0,00 | 0,20 | depende dos concretos `config`, `llm` e `tickets` |
| schemas | 5 | 0 | 0,00 | 0,00 | 1,00 | zona de dor pela fórmula; ver exceções |
| suggestion | 1 | 3 | 0,75 | 0,00 | 0,25 | depende dos concretos `config` e `llm` |
| tickets | 1 | 1 | 0,50 | 0,00 | 0,50 | fora da zona de dor (I = 0,50) |

Zona de dor = A < 0,5, I < 0,5 e D ≥ 0,5 ao mesmo tempo. Na v1, os
componentes nela são `config` e `llm` — exatamente onde moram as dores
do cenário: nomes físicos de modelos e chaves (`config.py`) e um cliente
de SDK por provider (`llm.py`), importados direto por todas as features.

## Componentes-alvo e estratégia

| componente | estratégia | por quê |
|---|---|---|
| `llm` | **Eliminar por inversão de dependência.** Some como componente: sai o cliente de SDK por provider e entram `ports.py` (o `Protocol Gateway`, com `complete` e `stream`) e `gateway_client.py` (o único componente que conhece o SDK e o gateway). | É o acoplamento no sentido exato do módulo 02: cada feature depende de detalhes voláteis (provider, formato, credencial). Depois da inversão, a feature depende de uma abstração estável. |
| `config` | **Dissolver.** Não existe mais um módulo central de configuração: cada consumidor lê o pouco que precisa do ambiente (`gateway_client.py` lê base URL, chave do gateway e timeout; `tickets.py` lê o caminho do arquivo). | Um módulo `config` sem classes e sem dependências tem sempre D = 1,00 pela fórmula, qualquer que seja o conteúdo — ele é folha por construção. Dissolvê-lo tira um falso positivo da métrica e tira os nomes físicos e as chaves de um lugar importado por todo mundo. |
| `classification`, `suggestion`, `extraction`, `report` | **Inverter a dependência.** Cada feature recebe um `Gateway` por injeção (parâmetro) e usa o nome lógico da sua capacidade (`classify`, `suggest`, `topics`, `extract`). Nenhuma feature importa `gateway_client` nem SDK. | Reduz Ce (de 3–4 para 2–3) e troca dependências concretas por uma abstração; o comportamento externo não muda. |
| `main` | **Virar raiz de composição.** Constrói o `GatewayClient` uma vez e o injeta nas features. É o único lugar que pode depender de `gateway_client`. | `main` com I = 1,00 é esperado e correto: compor é o trabalho dele. |
| `schemas`, `tickets` | **Não mexer.** São componentes estáveis por natureza (ver ADR da métrica): `schemas` são tipos de valor do domínio; `tickets` é um leitor puro do JSONL. A fórmula os marca, mas eles quase nunca mudam e nada neles depende de provider. | Mexer neles para agradar a fórmula seria desenhar o código em função da métrica, o que o enunciado proíbe. |

## Critério de pronto (baseado na métrica)

A refatoração está pronta quando, medido com o mesmo script:

1. nenhum componente está na zona de dor, exceto `schemas` e `tickets`,
   declarados no ADR da métrica como estáveis por natureza, com
   justificativa;
2. o código que chama o gateway (SDK ou cliente HTTP) fica em um único
   componente (`gateway_client`), identificado no README, e nenhum
   componente de feature o importa; só `main.py` depende dele;
3. `grep -rE "gpt-fake|claude-fake" app/` não retorna nada e
   `grep -rE "FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/` não retorna nada;
4. a suíte de caracterização passa sem alteração contra a aplicação
   refatorada, com um modelo `large` por trás de cada capacidade.

## Piloto — um único componente antes de escalar

Piloto: migrar só a F1 (`classification`) para o novo desenho —
criar `ports.py` e `gateway_client.py`, injetar o `Gateway` em
`classify()` e fazer `main.py` construir o cliente — mantendo F2, F3 e
F4 na `llm.py` antiga. Medição antes e depois do piloto (mesmo script):

| componente | antes (v1-coupled) | depois (piloto) |
|---|---|---|
| classification | Ca 1, Ce 3, I 0,75, A 0,00, D 0,25 | Ca 1, Ce 2, I 0,67, A 0,00, D 0,33 |
| llm | Ca 4, Ce 1, I 0,20, A 0,00, D 0,80 | Ca 3, Ce 1, I 0,25, A 0,00, D 0,75 |
| config | Ca 6, Ce 0, I 0,00, A 0,00, D 1,00 | Ca 5, Ce 0, I 0,00, A 0,00, D 1,00 |
| ports (novo) | — | Ca 2, Ce 0, I 0,00, A 1,00, D 0,00 |
| gateway_client (novo) | — | Ca 1, Ce 1, I 0,50, A 0,00, D 0,50 |

Leitura do piloto: o D de `classification` piorou um pouco (0,25 → 0,33)
porque Ce caiu de 3 para 2 e I se aproximou de 0,5 sem A para
compensar — o ganho do piloto não está no D da feature isolada, e sim
no fato de `classification` não depender mais de nenhum concreto de
provider e de `ports` nascer sobre a Main Sequence (A = 1, I = 0,
D = 0). O piloto provou o padrão (chamada pelo gateway com nome
lógico, F1 respondendo igual) antes de escalar; a melhora da métrica
só aparece quando as quatro features migram e `llm`/`config` somem.

## Revisão do plano

**Revisão 1 — `config` dissolvido em vez de abstraído.** O plano
original previa transformar `config.py` numa abstração (um `Protocol`
de settings). O piloto mostrou que isso só trocaria o nome do problema:
um módulo de settings continuaria sendo folha (Ce = 0) sem classes
abstratas próprias, mantendo D = 1,00, e continuaria sendo importado
por vários componentes. A decisão revisada foi dissolver o módulo —
cada consumidor lê o seu pedaço do ambiente — e registrar o motivo
neste plano e no ADR da métrica. O que mudou: `config.py` deixa de
existir na v2; o que não mudou: nenhuma chave de provider e nenhum nome
físico em `app/`.

**Revisão 2 — sem `llm.py` como adaptador.** O plano original previa
manter `llm.py` como adaptador fino sobre o gateway. O piloto mostrou
que manter o nome preservava um componente cuja única razão de existir
era acoplar SDKs; renomeá-lo para `gateway_client.py` e dar-lhe a
responsabilidade explícita de "único lugar que fala com o gateway"
deixa o critério de pronto verificável por `grep` e pela métrica.

## Handoff para o agente

O que foi entregue ao agente (este plano, a suíte de caracterização e
a medição da v1): o diagnóstico da v1 com as causas em `app/`, a
tabela de componentes-alvo acima, o critério de pronto e a ordem
(piloto na F1, depois escalar para F2, F3 e F4, sem mudar o
comportamento externo).

Como métrica e testes foram usados para aceitar ou rejeitar o que o
agente produziu:
- **Testes como juiz do comportamento:** depois de cada passo, a suíte
  de caracterização tinha de passar sem alteração. Qualquer mudança no
  corpo de uma resposta rejeitava o passo, e o agente tinha de voltar
  atrás — a suíte é idêntica entre `v1-coupled` e `v2-decoupled`
  (`git diff v1-coupled v2-decoupled -- tests/characterization/` vazio).
- **Métrica como juiz da estrutura:** depois de cada passo, o script
  `metrics/measure.py` era rodado sobre o código. Um passo que
  deixasse um componente de feature importando `gateway_client`, ou
  que mantivesse `llm`/`config` vivos, era rejeitado mesmo com os
  testes verdes. A aceitação final exigiu o critério de pronto acima,
  medido e versionado em `metrics/results/v2-decoupled.csv`.
- **Proibições verificadas por `grep`:** nenhum nome físico de modelo
  e nenhuma chave de provider em `app/` — verificado antes de marcar
  a tag `v2-decoupled`.
