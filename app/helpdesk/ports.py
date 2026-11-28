"""Portas: as abstrações de que as features dependem. Implementações ficam em adapters/."""

from collections.abc import AsyncIterator
from datetime import date
from typing import Protocol

from .schemas import ReportJob, TopicsReport


class LLMUnavailable(Exception):
    """O gateway não conseguiu responder (todos os destinos falharam, timeout, recusa por limite)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class LLMGateway(Protocol):
    """Pede uma capacidade lógica (ex.: "helpdesk-classify"); quem escolhe o modelo físico é o gateway.

    `timeout` é o orçamento de latência da feature, em segundos. Falhas viram LLMUnavailable.
    """

    async def complete(self, capability: str, task: str, content: str, timeout: float) -> str: ...

    def stream(self, capability: str, task: str, content: str, timeout: float) -> AsyncIterator[str]: ...


class TicketSource(Protocol):
    """Fonte dos tickets usados no relatório de temas."""

    def in_period(self, start: date, end: date) -> list[dict]: ...


class ReportJobStore(Protocol):
    """Estado das tarefas assíncronas do relatório de temas."""

    def create(self, total: int) -> ReportJob: ...

    def get(self, job_id: str) -> ReportJob | None: ...

    def running(self, job_id: str, processed: int) -> None: ...

    def done(self, job_id: str, result: TopicsReport) -> None: ...

    def failed(self, job_id: str, reason: str) -> None: ...
