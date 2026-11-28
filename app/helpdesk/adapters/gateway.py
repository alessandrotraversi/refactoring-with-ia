"""Único componente que fala com o AI Gateway (API compatível com OpenAI do LiteLLM)."""

from openai import OpenAI

from ..ports import LLMGateway

MAX_OUTPUT_TOKENS = 2000


class GatewayClient(LLMGateway):
    def __init__(self, base_url: str, api_key: str):
        self._client = OpenAI(base_url=f"{base_url}/v1", api_key=api_key)

    def complete(self, capability: str, task: str, content: str) -> str:
        response = self._client.chat.completions.create(
            model=capability,
            max_tokens=MAX_OUTPUT_TOKENS,
            messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
        )
        return response.choices[0].message.content
