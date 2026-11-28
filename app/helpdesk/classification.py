import json

from .ports import LLMGateway
from .schemas import Classification, InvalidModelOutput, TicketInput

CAPABILITY = "helpdesk-classify"
CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


class Classifier:
    def __init__(self, llm: LLMGateway):
        self._llm = llm

    def classify(self, ticket: TicketInput) -> Classification:
        data = json.loads(self._llm.complete(CAPABILITY, "classify", ticket.text))
        if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
            raise InvalidModelOutput("Classificação fora dos valores permitidos")
        return Classification(ticket_id=ticket.ticket_id, **data)
