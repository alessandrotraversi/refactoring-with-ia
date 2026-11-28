from .ports import LLMGateway
from .schemas import ReplySuggestion, TicketInput

CAPABILITY = "helpdesk-suggest"


class ReplySuggester:
    def __init__(self, llm: LLMGateway):
        self._llm = llm

    def suggest(self, ticket: TicketInput) -> ReplySuggestion:
        text = self._llm.complete(CAPABILITY, "suggest", ticket.text)
        return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)
