import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .adapters.gateway import GatewayClient
from .adapters.tickets_file import JsonlTicketSource
from .classification import Classifier
from .extraction import OrderExtractor
from .report import TopicsReporter
from .schemas import (Classification, InvalidModelOutput, InvalidPeriod, OrderData, PeriodInput,
                      ReplySuggestion, TicketInput, TopicsReport)
from .suggestion import ReplySuggester

# Ponto de composição: o único lugar que lê o ambiente e conhece as implementações concretas.
gateway = GatewayClient(os.environ["GATEWAY_URL"], os.environ["GATEWAY_API_KEY"])
tickets = JsonlTicketSource(os.environ.get("TICKETS_FILE", "/data/tickets.jsonl"))

classifier = Classifier(gateway)
suggester = ReplySuggester(gateway)
extractor = OrderExtractor(gateway)
reporter = TopicsReporter(gateway, tickets)

app = FastAPI(title="Helpdesk")


@app.exception_handler(InvalidModelOutput)
def invalid_model_output(request: Request, exc: InvalidModelOutput):
    return JSONResponse({"detail": exc.detail}, status_code=502)


@app.exception_handler(InvalidPeriod)
def invalid_period(request: Request, exc: InvalidPeriod):
    return JSONResponse({"detail": exc.detail}, status_code=422)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets/classification")
def classify_ticket(ticket: TicketInput) -> Classification:
    return classifier.classify(ticket)


@app.post("/tickets/reply-suggestion")
def suggest_reply(ticket: TicketInput) -> ReplySuggestion:
    return suggester.suggest(ticket)


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    return extractor.extract(ticket)


@app.post("/reports/topics")
def topics_report(period: PeriodInput) -> TopicsReport:
    return reporter.topics(period)
