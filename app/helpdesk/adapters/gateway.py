"""Único componente que fala com o AI Gateway (API compatível com OpenAI do LiteLLM).

Retry e fallback moram no gateway (ADR 0004): aqui o SDK roda com max_retries=0, senão as
tentativas se multiplicam (SDK × gateway). O timeout de cada chamada vem da feature.
"""

from collections.abc import AsyncIterator

import openai
from openai import AsyncOpenAI

from ..ports import LLMGateway, LLMUnavailable

MAX_OUTPUT_TOKENS = 2000


class GatewayClient(LLMGateway):
    def __init__(self, base_url: str, api_key: str):
        self._client = AsyncOpenAI(base_url=f"{base_url}/v1", api_key=api_key, max_retries=0)

    @staticmethod
    def _messages(task: str, content: str) -> list[dict]:
        return [{"role": "user", "content": f"TASK: {task}\n{content}"}]

    async def complete(self, capability: str, task: str, content: str, timeout: float) -> str:
        try:
            response = await self._client.chat.completions.create(
                model=capability, max_tokens=MAX_OUTPUT_TOKENS,
                messages=self._messages(task, content), timeout=timeout,
            )
        except openai.APIError as exc:
            raise LLMUnavailable(_reason(exc)) from exc
        return response.choices[0].message.content

    async def stream(self, capability: str, task: str, content: str, timeout: float) -> AsyncIterator[str]:
        try:
            response = await self._client.chat.completions.create(
                model=capability, max_tokens=MAX_OUTPUT_TOKENS, stream=True,
                messages=self._messages(task, content), timeout=timeout,
            )
            async for chunk in response:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except openai.APIError as exc:
            raise LLMUnavailable(_reason(exc)) from exc


def _reason(exc: openai.APIError) -> str:
    if isinstance(exc, openai.APITimeoutError):
        return "timeout ao chamar o gateway"
    status = getattr(exc, "status_code", None)
    body = exc.body if isinstance(exc.body, dict) else {}
    message = body.get("message") or (body.get("error") or {}).get("message") or exc.message
    # O LiteLLM anexa a lista de fallbacks à mensagem; para o cliente basta a primeira linha.
    message = str(message).split("\n")[0][:200]
    return f"gateway {status}: {message}" if status else message
