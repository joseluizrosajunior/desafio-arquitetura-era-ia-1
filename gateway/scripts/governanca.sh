#!/usr/bin/env bash
# Roteiro de governança: demonstra uma requisição recusada por orçamento
# e outra recusada por limite de requisições, sem que nenhuma das duas
# chegue ao provider (o número de chamadas em /admin/calls não aumenta
# com as requisições recusadas).
#
# Pré-requisitos: compose no ar, .env preenchido (LITELLM_MASTER_KEY),
# curl e jq instalados. Uso, da raiz do repositório:
#
#     set -a; source .env; set +a
#     bash gateway/scripts/governanca.sh
#
# O script cria duas chaves virtuais no gateway pela API de chaves
# (sem passo manual), usa cada uma até a recusa e apaga as chaves no fim.
set -euo pipefail

GATEWAY_URL="${GATEWAY_URL:-http://localhost:4000}"
ADMIN_URL="${PROVIDER_ADMIN_URL:-http://localhost:8090}"
: "${LITELLM_MASTER_KEY:?defina LITELLM_MASTER_KEY (source .env)}"

auth=(-H "Authorization: Bearer ${LITELLM_MASTER_KEY}" -H "Content-Type: application/json")

calls_count() {
  curl -s "${ADMIN_URL}/admin/calls?last=5000" | jq 'length'
}

create_key() {
  # $1 = corpo JSON extra (max_budget ou rpm_limit)
  curl -s -X POST "${GATEWAY_URL}/key/generate" "${auth[@]}" \
    -d "{\"models\": [\"classify\"], $1}" | jq -r '.key'
}

delete_key() {
  curl -s -X POST "${GATEWAY_URL}/key/delete" "${auth[@]}" \
    -d "{\"keys\": [\"$1\"]}" > /dev/null || true
}

call_classify() {
  # $1 = chave. Imprime o status HTTP da chamada ao gateway.
  curl -s -o /tmp/governanca-resposta.json -w '%{http_code}' \
    -X POST "${GATEWAY_URL}/v1/chat/completions" \
    -H "Authorization: Bearer $1" -H "Content-Type: application/json" \
    -d '{"model": "classify", "messages": [{"role": "user", "content": "TASK: classify\nMeu pedido não chegou"}]}'
}

echo "== reset do provider e contagem inicial =="
curl -s -X POST "${ADMIN_URL}/admin/reset" > /dev/null
echo "chamadas no provider: $(calls_count)"

echo
echo "== 1) chave com orçamento (max_budget = US\$ 0,0001) =="
budget_key="$(create_key '"max_budget": 0.0001')"
echo "chave criada: ${budget_key:0:8}... (orçamento de US\$ 0,0001)"
# A primeira chamada passa e consome mais que o orçamento (preços
# declarados em gateway/config.yaml); a seguinte é recusada pelo
# gateway antes de chegar ao provider.
for i in 1 2 3 4 5; do
  before="$(calls_count)"
  status="$(call_classify "${budget_key}")"
  after="$(calls_count)"
  echo "tentativa ${i}: status ${status}; chamadas no provider ${before} -> ${after}"
  if [ "${status}" != "200" ]; then
    echo "recusada por orçamento. Corpo da recusa:"
    cat /tmp/governanca-resposta.json; echo
    if [ "${before}" != "${after}" ]; then
      echo "ERRO: a requisição recusada chegou ao provider" >&2; exit 1
    fi
    break
  fi
  sleep 2  # espera o gasto ser registrado no banco do gateway
  if [ "${i}" = "5" ]; then
    echo "ERRO: o orçamento nunca recusou" >&2; exit 1
  fi
done
delete_key "${budget_key}"

echo
echo "== 2) chave com limite de requisições (rpm_limit = 1) =="
rpm_key="$(create_key '"rpm_limit": 1')"
echo "chave criada: ${rpm_key:0:8}... (limite de 1 requisição/minuto)"
before="$(calls_count)"
status="$(call_classify "${rpm_key}")"
after="$(calls_count)"
echo "primeira chamada: status ${status}; chamadas no provider ${before} -> ${after}"
before="$(calls_count)"
status="$(call_classify "${rpm_key}")"
after="$(calls_count)"
echo "segunda chamada imediata: status ${status}; chamadas no provider ${before} -> ${after}"
if [ "${status}" = "200" ]; then
  echo "ERRO: o limite de requisições não recusou a segunda chamada" >&2; exit 1
fi
echo "recusada por limite de requisições. Corpo da recusa:"
cat /tmp/governanca-resposta.json; echo
if [ "${before}" != "${after}" ]; then
  echo "ERRO: a requisição recusada chegou ao provider" >&2; exit 1
fi
delete_key "${rpm_key}"

echo
echo "Governança demonstrada: orçamento e limite recusam no gateway,"
echo "sem gerar chamada no provider."
