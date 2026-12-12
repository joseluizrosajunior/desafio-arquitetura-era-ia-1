# 0003. Endereçar modelos por capacidades lógicas, uma por feature

- Status: aceita
- Data: 2026-12-11
- Nível: solução

## Contexto

Na v1, cada feature conhece o provider e o nome físico do modelo:
F1 e F4 na OpenAI (`gpt-fake-large`), F2 e F3 na Anthropic
(`claude-fake-large`), escritos em `config.py`. Trocar o modelo de uma
feature exige mudar código e reconstruir a aplicação.

Com o gateway na frente (ADR-0002), a aplicação pode pedir uma
**capacidade** e deixar o mapeamento para modelo físico na
infraestrutura. A pergunta é a granularidade dos nomes lógicos: um
nome por tamanho de modelo, um por tarefa, ou um por feature?

## Opções consideradas

1. Nomes por tamanho: `large` e `mini` para todas as features.
2. Nomes por tarefa do modelo: `classify`, `suggest`, `topics`,
   `extract` — que, neste helpdesk, coincidem com as features.
3. Um nome único, `helpdesk`, para tudo.

## Decisão

A opção 2, uma capacidade lógica por feature: **`classify`** (F1),
**`suggest`** (F2), **`topics`** (F3) e **`extract`** (F4). O
mapeamento inicial preserva os modelos da v1, todos `large`:

| capacidade | feature | primário | fallback técnico | modelo fraco |
|---|---|---|---|---|
| `classify` | F1 classificação | `gpt-fake-large` | `claude-fake-large` | `gpt-fake-mini` |
| `suggest` | F2 sugestão | `claude-fake-large` | `gpt-fake-large` | `claude-fake-mini` |
| `topics` | F3 relatório | `claude-fake-large` | `gpt-fake-large` | `claude-fake-mini` |
| `extract` | F4 extração | `gpt-fake-large` | `claude-fake-large` | — (ver ADR-0005) |

Um nome por feature (e não por tamanho) porque a política de fallback
com modelo fraco é uma decisão de produto por feature (ADR-0005): com
um nome `large` compartilhado, não haveria como aceitar o `mini` na
classificação e recusá-lo na extração. O custo é quatro entradas a
mais na configuração do gateway — barato perto da decisão que ele
permite expressar.

Os destinos de fallback são nomes lógicos próprios (`classify-fallback`,
`classify-mini`, etc.) declarados em `gateway/config.yaml`, para que a
cadeia de tentativas seja legível na configuração e conferível em
`/admin/calls`.

## Consequências

- Nenhum nome físico aparece em `app/`; trocar o modelo por trás de uma
  capacidade é editar `gateway/config.yaml` e reiniciar só o gateway.
- Cada feature pode evoluir de modelo de forma independente (ex.:
  baratear só a classificação) sem tocar nas outras.
- A tabela de capacidades do README é o contrato operacional: ela e
  `gateway/config.yaml` precisam andar juntas.

## Evidência

- `gateway/config.yaml`: `model_list` com as capacidades acima e os
  preços por token declarados.
- `grep -rE "gpt-fake|claude-fake" app/` não retorna nada.
- As features usam só o nome lógico: `CAPABILITY = "classify"` em
  `app/helpdesk/classification.py`, e o equivalente nas outras três.
