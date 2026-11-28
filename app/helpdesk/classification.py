"""F1 Classificar ticket. Síncrona: o cliente espera a confirmação na tela (ADR 0003)."""

import json

from .ports import LLMGateway
from .schemas import Classification, InvalidModelOutput, TicketInput

CAPABILITY = "helpdesk-classify"
# Orçamento de latência: pior caso do gateway é 3 destinos × 4 s de timeout = 12 s (ADR 0004).
# Acima disso a feature desiste com erro explícito, sempre antes dos 15 s do requisito.
TIMEOUT_S = 14
CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


class Classifier:
    def __init__(self, llm: LLMGateway):
        self._llm = llm

    async def classify(self, ticket: TicketInput) -> Classification:
        data = json.loads(await self._llm.complete(CAPABILITY, "classify", ticket.text, TIMEOUT_S))
        if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
            raise InvalidModelOutput("Classificação fora dos valores permitidos")
        return Classification(ticket_id=ticket.ticket_id, **data)
