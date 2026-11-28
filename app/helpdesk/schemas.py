from datetime import date

from pydantic import BaseModel, Field


class TicketInput(BaseModel):
    ticket_id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class Classification(BaseModel):
    ticket_id: str
    category: str
    priority: str


class ReplySuggestion(BaseModel):
    ticket_id: str
    suggestion: str


class OrderData(BaseModel):
    ticket_id: str
    order_number: str | None
    product: str | None


class PeriodInput(BaseModel):
    start: date
    end: date


class Topic(BaseModel):
    topic: str
    count: int
    examples: list[str]


class TopicsReport(BaseModel):
    start: date
    end: date
    total_tickets: int
    topics: list[Topic]


class InvalidModelOutput(Exception):
    """O modelo respondeu algo fora do contrato da feature (vira 502, como na v1)."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class InvalidPeriod(Exception):
    """Período de relatório inválido (vira 422, como na v1)."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class ReportJob(BaseModel):
    """Estado de uma tarefa do relatório de temas (Asynchronous Request-Reply)."""

    id: str
    state: str  # pending | running | done | failed
    processed: int = 0
    total: int = 0
    reason: str | None = None
    result: TopicsReport | None = None

    @property
    def progress(self) -> str:
        return f"{self.processed}/{self.total}"
