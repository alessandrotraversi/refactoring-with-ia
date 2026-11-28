"""F4 Extrair dados do pedido. Síncrona: alimenta uma automação sem revisão humana (ADR 0003).

Sem fallback para modelo fraco (ADR 0004): o mini confunde nota fiscal com pedido e perde o
produto; sem modelo large disponível, a feature falha explicitamente (503).
"""

import json
import re

from .ports import LLMGateway
from .schemas import InvalidModelOutput, OrderData, TicketInput

CAPABILITY = "helpdesk-extract"
# Pior caso do gateway: 2 destinos × 4 s de timeout = 8 s.
TIMEOUT_S = 14
ORDER_FORMAT = re.compile(r"^#\d{6}$")


class OrderExtractor:
    def __init__(self, llm: LLMGateway):
        self._llm = llm

    async def extract(self, ticket: TicketInput) -> OrderData:
        data = json.loads(await self._llm.complete(CAPABILITY, "extract", ticket.text, TIMEOUT_S))
        order_number = data.get("order_number")
        if order_number is not None and not ORDER_FORMAT.match(order_number):
            raise InvalidModelOutput("Número de pedido em formato inválido")
        return OrderData(ticket_id=ticket.ticket_id, order_number=order_number, product=data.get("product"))
