# 0001. Aceitar só providers atrás do gateway, com teto de gasto mensal

- Status: aceita
- Data: 2026-12-11
- Nível: corporativa

## Contexto

O helpdesk colocou IA em quatro pontos do atendimento chamando dois
providers direto do código, com as chaves na configuração da aplicação
e os nomes dos modelos escritos no código. Três meses depois: o
relatório mensal morre no proxy, o atendente espera 15 s por uma
sugestão, a instabilidade de um provider para metade do helpdesk e
trocar um modelo exige deploy (ver "Diagnóstico da v1" no README).

A decisão de quais providers a empresa aceita, onde as credenciais
podem viver e quanto a IA pode custar não é de um serviço isolado: ela
vale para qualquer sistema que chame um modelo, e quem precisa
participar dela é a empresa, não um time de feature.

## Opções consideradas

1. Cada serviço escolhe o provider, guarda a própria chave e controla
   o próprio gasto (o estado da v1).
2. Um provider único aprovado para a empresa inteira, chamado direto
   pelos serviços.
3. Providers aprovados em lista, sempre atrás de um gateway corporativo
   que guarda as credenciais, aplica orçamento e limite por chave e
   registra o uso; nenhum serviço chama provider direto.

## Decisão

A opção 3. A empresa mantém uma lista curta de providers aprovados
(hoje: os dois providers simulados do ambiente; em produção, os
equivalentes reais). Nenhum serviço guarda chave de provider nem nome
físico de modelo: serviços pedem **capacidades lógicas** ao gateway,
com uma chave do próprio gateway. Cada chave do gateway tem orçamento
e limite de requisições; o teto de gasto mensal com IA é definido pela
empresa e repartido em orçamentos por chave (ver ADR-0006). Trocar de
provider ou de modelo é uma mudança de configuração do gateway, não
um projeto em cada serviço.

## Consequências

- Credencial, custo, limite e resiliência têm um lugar só para operar
  e auditar.
- O gateway vira peça crítica: precisa de alta disponibilidade, banco
  próprio para chaves e gasto (ver ADR-0002) e dono claro.
- Um serviço novo não ganha acesso a modelo sem uma chave com
  orçamento — o custo nasce limitado, não descoberto na fatura.

## Evidência

- `grep -rE "gpt-fake|claude-fake" app/` não retorna nada;
  `grep -rE "FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/` não retorna nada.
- O roteiro de governança do README mostra recusa por orçamento e por
  limite antes de chegar ao provider (`/admin/calls` não aumenta).
- A troca de modelo do README altera só `gateway/config.yaml` e
  reinicia só o serviço `gateway`.
