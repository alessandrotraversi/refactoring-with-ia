"""Estado das tarefas do relatório em memória do processo (ADR 0003: reinício não é cobrado)."""

import uuid

from ..ports import ReportJobStore
from ..schemas import ReportJob, TopicsReport


class InMemoryReportJobs(ReportJobStore):
    def __init__(self):
        self._jobs: dict[str, ReportJob] = {}

    def create(self, total: int) -> ReportJob:
        job = ReportJob(id=uuid.uuid4().hex[:12], state="pending", total=total)
        self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> ReportJob | None:
        return self._jobs.get(job_id)

    def running(self, job_id: str, processed: int) -> None:
        self._jobs[job_id].state = "running"
        self._jobs[job_id].processed = processed

    def done(self, job_id: str, result: TopicsReport) -> None:
        job = self._jobs[job_id]
        job.state, job.processed, job.result = "done", job.total, result

    def failed(self, job_id: str, reason: str) -> None:
        self._jobs[job_id].state = "failed"
        self._jobs[job_id].reason = reason
