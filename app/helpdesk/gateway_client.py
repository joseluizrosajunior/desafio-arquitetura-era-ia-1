"""Cliente do AI Gateway.

Este é o ÚNICO componente de ``app/`` que fala com um modelo — e fala
só com o gateway, pela API compatível com OpenAI, usando nomes lógicos
de capacidades (``classify``, ``suggest``, ``topics``, ``extract``).
Nenhum nome físico de modelo e nenhuma chave de provider aparece aqui
nem em nenhum outro módulo de ``app/``: a aplicação usa uma chave do
próprio gateway (``GATEWAY_API_KEY``) e o gateway guarda as chaves dos
providers.

Resiliência (ver ADR-0005): o timeout por requisição e os retries com
backoff vivem no gateway (``gateway/config.yaml``); aqui o SDK é
configurado com ``max_retries=0`` para os retries não se multiplicarem
(SDK x gateway), e com um timeout total de 15 s, para nenhuma feature
síncrona ficar pendurada quando o provider trava.
"""

import os
from typing import Iterator

from openai import OpenAI, OpenAIError

from .ports import Gateway, GatewayUnavailable

DEFAULT_BASE_URL = "http://gateway:4000/v1"
# Timeout total da chamada vista pela aplicação (ver requisito 6: nenhuma
# síncrona fica pendurada; responde com sucesso via fallback ou com erro
# explícito em até 15 s).
DEFAULT_TIMEOUT_SECONDS = 15.0


class GatewayClient(Gateway):
    """Adaptador OpenAI-compatível sobre o gateway. Implementa ``Gateway``."""

    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 timeout: float | None = None):
        self._client = OpenAI(
            base_url=base_url or os.environ.get("GATEWAY_BASE_URL", DEFAULT_BASE_URL),
            api_key=api_key or os.environ["GATEWAY_API_KEY"],
            timeout=timeout if timeout is not None else float(
                os.environ.get("GATEWAY_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)),
            max_retries=0,
        )

    def complete(self, capability: str, task: str, content: str,
                 max_tokens: int = 2000) -> str:
        try:
            # F3 é assíncrona: o relatório pode esperar o destino large
            # (saída longa) e ainda o fallback, sem o teto das síncronas.
            client = (self._client.with_options(timeout=60.0)
                      if capability == "topics" else self._client)
            response = client.chat.completions.create(
                model=capability,
                messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
                max_tokens=max_tokens,
            )
        except OpenAIError as exc:
            raise GatewayUnavailable(
                f"Capacidade '{capability}' indisponível: {exc}") from exc
        return response.choices[0].message.content or ""

    def stream(self, capability: str, task: str, content: str,
               max_tokens: int = 2000) -> Iterator[str]:
        try:
            stream = self._client.chat.completions.create(
                model=capability,
                messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
                max_tokens=max_tokens,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except OpenAIError as exc:
            # Inclui a falha no meio do stream (midstream_error): quem
            # chama transforma isto no evento `error` do SSE.
            raise GatewayUnavailable(
                f"Capacidade '{capability}' interrompida: {exc}") from exc
