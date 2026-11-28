import json
import re

from .ports import LLMGateway
from .schemas import InvalidModelOutput, OrderData, TicketInput

CAPABILITY = "helpdesk-extract"
ORDER_FORMAT = re.compile(r"^#\d{6}$")


class OrderExtractor:
    def __init__(self, llm: LLMGateway):
        self._llm = llm

    def extract(self, ticket: TicketInput) -> OrderData:
        data = json.loads(self._llm.complete(CAPABILITY, "extract", ticket.text))
        order_number = data.get("order_number")
        if order_number is not None and not ORDER_FORMAT.match(order_number):
            raise InvalidModelOutput("Número de pedido em formato inválido")
        return OrderData(ticket_id=ticket.ticket_id, order_number=order_number, product=data.get("product"))
