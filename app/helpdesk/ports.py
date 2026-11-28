"""Portas: as abstrações de que as features dependem. Implementações ficam em adapters/."""

from datetime import date
from typing import Protocol


class LLMGateway(Protocol):
    """Pede uma capacidade lógica (ex.: "helpdesk-classify"); quem escolhe o modelo físico é o gateway."""

    def complete(self, capability: str, task: str, content: str) -> str: ...


class TicketSource(Protocol):
    """Fonte dos tickets usados no relatório de temas."""

    def in_period(self, start: date, end: date) -> list[dict]: ...
