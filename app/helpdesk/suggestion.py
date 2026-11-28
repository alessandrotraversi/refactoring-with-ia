"""F2 Sugerir resposta. Streaming: o atendente começa a ler assim que o texto aparece (ADR 0003)."""

from collections.abc import AsyncIterator

from .ports import LLMGateway
from .schemas import TicketInput

CAPABILITY = "helpdesk-suggest"
# Maior silêncio aceito entre trechos. Antes do primeiro trecho o gateway pode percorrer a
# cadeia de fallback (até 3 destinos × 5 s de stream_timeout = 15 s).
TIMEOUT_S = 20


class ReplySuggester:
    def __init__(self, llm: LLMGateway):
        self._llm = llm

    def stream(self, ticket: TicketInput) -> AsyncIterator[str]:
        """Trechos do texto da sugestão, na ordem em que o modelo gera."""
        return self._llm.stream(CAPABILITY, "suggest", ticket.text, TIMEOUT_S)
