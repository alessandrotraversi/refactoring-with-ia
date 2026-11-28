"""Suíte de aceite da main: verifica pela borda (BASE_URL) e pelo /admin/calls do provider-fake
os requisitos de experiência, a política de fallback e a governança declarados no README e nos ADRs.

Cada teste começa com o provider no modo normal e o registro de chamadas limpo.
"""

import json
import os
import time

import httpx
import pytest

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://localhost:4000")
TICKET = {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}
LARGE = {"openai": "gpt-fake-large", "anthropic": "claude-fake-large"}
MINI = {"openai": "gpt-fake-mini", "anthropic": "claude-fake-mini"}
# Máximo de tentativas por destino declarado no README (1 + 2 retries).
MAX_ATTEMPTS_PER_DESTINATION = 3


class Provider:
    def __init__(self):
        self.http = httpx.Client(base_url=PROVIDER_URL, timeout=10)

    def reset(self):
        self.http.post("/admin/reset").raise_for_status()

    def fail(self, provider: str, mode: str, model: str | None = None):
        body = {"provider": provider, "mode": mode}
        if model:
            body["model"] = model
        self.http.post("/admin/failures", json=body).raise_for_status()

    def calls(self, task: str | None = None) -> list[dict]:
        """Chamadas em ordem cronológica."""
        items = list(reversed(self.http.get("/admin/calls", params={"last": 5000}).json()))
        return [c for c in items if task is None or c["task"] == task]


@pytest.fixture()
def provider():
    p = Provider()
    p.reset()
    yield p
    p.reset()


@pytest.fixture(scope="session")
def api():
    with httpx.Client(base_url=BASE_URL, timeout=90) as client:
        yield client


def read_sse_timed(response) -> list[tuple[float, str, dict]]:
    """[(segundos desde o início, evento, dados)] de um stream SSE."""
    start, out, event = time.monotonic(), [], "message"
    for line in response.iter_lines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            out.append((time.monotonic() - start, event, json.loads(line[5:].strip())))
            event = "message"
    return out


def wait_report(api, location: str, timeout: float = 150) -> httpx.Response:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = api.get(location, follow_redirects=False)
        assert response.status_code != 504
        if response.status_code != 200 or response.json()["state"] == "failed":
            return response
        time.sleep(1)
    raise AssertionError(f"relatório não terminou em {timeout} s")
