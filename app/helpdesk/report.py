"""F3 Relatório de temas. Asynchronous Request-Reply: ninguém fica esperando (ADR 0003)."""

import asyncio
import json

from .ports import LLMGateway, LLMUnavailable, ReportJobStore, TicketSource
from .schemas import InvalidPeriod, PeriodInput, ReportJob, Topic, TopicsReport

CAPABILITY = "helpdesk-topics"
# O contexto dos modelos é de 8.000 tokens: 150 tickets ≈ 6.700 tokens de entrada.
TICKETS_PER_CALL = 150
# Lotes em paralelo: o mês (34 lotes × ~9,8 s) cai de ~5,5 min para ~50 s.
CONCURRENCY = 8
# Por lote: pior caso do gateway é 3 destinos × 15 s de timeout = 45 s, mais o backoff.
# Uma tarefa que não consegue terminar chega a "failed" antes de 60 s (fail-fast no 1º lote).
TIMEOUT_S = 55


class TopicsReporter:
    def __init__(self, llm: LLMGateway, tickets: TicketSource, jobs: ReportJobStore):
        self._llm = llm
        self._tickets = tickets
        self._jobs = jobs
        self._running: set[asyncio.Task] = set()

    def start(self, period: PeriodInput) -> ReportJob:
        """Valida, registra a tarefa e devolve na hora; o processamento segue em segundo plano."""
        if period.start > period.end:
            raise InvalidPeriod("A data inicial é posterior à data final")
        selected = self._tickets.in_period(period.start, period.end)
        job = self._jobs.create(total=len(selected))
        task = asyncio.create_task(self._run(job.id, period, selected))
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        return job

    def status(self, job_id: str) -> ReportJob | None:
        return self._jobs.get(job_id)

    async def _run(self, job_id: str, period: PeriodInput, selected: list[dict]) -> None:
        try:
            report = await self._build(job_id, period, selected)
        except Exception as exc:  # nunca deixar a tarefa presa em "running"
            first = exc.exceptions[0] if isinstance(exc, ExceptionGroup) else exc
            if isinstance(first, LLMUnavailable):
                reason = f"Não foi possível gerar o relatório: {first.reason}"
            else:
                reason = f"Erro inesperado ao gerar o relatório: {first!r}"
            self._jobs.failed(job_id, reason[:500])
        else:
            self._jobs.done(job_id, report)

    async def _build(self, job_id: str, period: PeriodInput, selected: list[dict]) -> TopicsReport:
        batches = [selected[i:i + TICKETS_PER_CALL] for i in range(0, len(selected), TICKETS_PER_CALL)]
        limit = asyncio.Semaphore(CONCURRENCY)
        processed = 0
        self._jobs.running(job_id, processed)

        async def one(batch: list[dict]) -> dict:
            nonlocal processed
            async with limit:
                content = "\n".join(f"[{t['id']}] {t['text']}" for t in batch)
                answer = json.loads(await self._llm.complete(CAPABILITY, "topics", content, TIMEOUT_S))
            processed += len(batch)
            self._jobs.running(job_id, processed)
            return answer

        # Fail-fast: o primeiro lote que falha cancela os outros (TaskGroup).
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(one(b)) for b in batches]
        answers = [t.result() for t in tasks]

        # Junta na ordem dos lotes, como a v1: o resultado é o mesmo do processamento sequencial.
        totals: dict[str, dict] = {}
        for answer in answers:
            for item in answer["topics"]:
                current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
                current["count"] += item["count"]
                current["examples"] = (current["examples"] + item["examples"])[:3]

        items = [Topic(topic=name, **data) for name, data in totals.items()]
        items.sort(key=lambda t: (-t.count, t.topic))
        return TopicsReport(start=period.start, end=period.end, total_tickets=len(selected), topics=items)
