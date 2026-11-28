import json
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from .adapters.gateway import GatewayClient
from .adapters.memory_jobs import InMemoryReportJobs
from .adapters.tickets_file import JsonlTicketSource
from .classification import Classifier
from .extraction import OrderExtractor
from .ports import LLMUnavailable
from .report import TopicsReporter
from .schemas import (Classification, InvalidModelOutput, InvalidPeriod, OrderData, PeriodInput,
                      TicketInput, TopicsReport)
from .suggestion import ReplySuggester

# Ponto de composição: o único lugar que lê o ambiente e conhece as implementações concretas.
gateway = GatewayClient(os.environ["GATEWAY_URL"], os.environ["GATEWAY_API_KEY"])
tickets = JsonlTicketSource(os.environ.get("TICKETS_FILE", "/data/tickets.jsonl"))

classifier = Classifier(gateway)
suggester = ReplySuggester(gateway)
extractor = OrderExtractor(gateway)
reporter = TopicsReporter(gateway, tickets, InMemoryReportJobs())

REPORT_RETRY_AFTER_S = 5
INTERRUPTED = "A geração foi interrompida"

app = FastAPI(title="Helpdesk")


@app.exception_handler(InvalidModelOutput)
async def invalid_model_output(request: Request, exc: InvalidModelOutput):
    return JSONResponse({"detail": exc.detail}, status_code=502)


@app.exception_handler(InvalidPeriod)
async def invalid_period(request: Request, exc: InvalidPeriod):
    return JSONResponse({"detail": exc.detail}, status_code=422)


@app.exception_handler(LLMUnavailable)
async def llm_unavailable(request: Request, exc: LLMUnavailable):
    # Erro explícito e rápido (nunca o 504 da borda): nenhum destino aceito pela política respondeu.
    return JSONResponse({"detail": "Nenhum modelo disponível para esta feature", "reason": exc.reason},
                        status_code=503)


@app.get("/health")
async def health():
    return {"status": "ok"}


# ---------- F1: síncrono ----------

@app.post("/tickets/classification")
async def classify_ticket(ticket: TicketInput) -> Classification:
    return await classifier.classify(ticket)


# ---------- F4: síncrono ----------

@app.post("/tickets/extraction")
async def extract_order_data(ticket: TicketInput) -> OrderData:
    return await extractor.extract(ticket)


# ---------- F2: streaming (SSE) ----------

def sse(data: dict, event: str | None = None) -> str:
    head = f"event: {event}\n" if event else ""
    return f"{head}data: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/tickets/reply-suggestion")
async def suggest_reply(ticket: TicketInput):
    chunks = suggester.stream(ticket)
    # Espera o primeiro trecho antes de enviar o 200: se nenhum destino responder,
    # o cliente recebe um 503 explícito em vez de um stream vazio.
    try:
        first = await anext(chunks)
    except StopAsyncIteration:
        first = ""

    async def events():
        try:
            if first:
                yield sse({"chunk": first})
            async for chunk in chunks:
                yield sse({"chunk": chunk})
        except LLMUnavailable:
            # O 200 já foi enviado: o erro vai dentro do próprio stream.
            yield sse({"ticket_id": ticket.ticket_id, "message": INTERRUPTED}, event="error")
            return
        yield sse({"ticket_id": ticket.ticket_id}, event="end")

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",  # a borda (nginx) não acumula a resposta
    })


# ---------- F3: Asynchronous Request-Reply ----------

@app.post("/reports/topics", status_code=202)
async def topics_report(period: PeriodInput):
    job = reporter.start(period)
    return JSONResponse(
        {"id": job.id, "state": job.state, "progress": job.progress},
        status_code=202,
        headers={"Location": f"/reports/topics/status/{job.id}", "Retry-After": str(REPORT_RETRY_AFTER_S)},
    )


@app.get("/reports/topics/status/{job_id}")
async def topics_report_status(job_id: str):
    job = reporter.status(job_id)
    if job is None:
        return JSONResponse({"detail": "Relatório não encontrado"}, status_code=404)
    if job.state == "done":
        return RedirectResponse(f"/reports/topics/{job.id}", status_code=303)
    body = {"id": job.id, "state": job.state, "progress": job.progress}
    if job.state == "failed":
        body["reason"] = job.reason
        return JSONResponse(body)
    return JSONResponse(body, headers={"Retry-After": str(REPORT_RETRY_AFTER_S)})


@app.get("/reports/topics/{job_id}")
async def topics_report_result(job_id: str) -> TopicsReport:
    job = reporter.status(job_id)
    if job is None:
        return JSONResponse({"detail": "Relatório não encontrado"}, status_code=404)
    if job.state != "done":
        return JSONResponse({"detail": "Relatório ainda não está pronto", "state": job.state,
                             "status": f"/reports/topics/status/{job.id}"}, status_code=409)
    return job.result
