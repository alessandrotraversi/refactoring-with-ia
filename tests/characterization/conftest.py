"""Suíte de caracterização (Feathers): fixa o comportamento observado da v1-coupled.

Exercita as 4 features pela borda (BASE_URL, padrão http://localhost:8000) e fixa
status HTTP e corpo das respostas. Usa os endpoints /admin do provider-fake apenas
para garantir que ele está no modo normal antes da suíte.
"""

import json
import os
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
GOLDEN = Path(__file__).parent / "golden"


@pytest.fixture(scope="session", autouse=True)
def provider_normal():
    httpx.post(f"{PROVIDER_URL}/admin/reset", timeout=10).raise_for_status()
    yield


@pytest.fixture(scope="session")
def api():
    with httpx.Client(base_url=BASE_URL, timeout=60) as client:
        yield client


def golden(name: str):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def read_sse(response) -> list[tuple[str, dict]]:
    """Lê um stream SSE e devolve [(evento, dados)], com "message" para linhas sem `event:`."""
    events, event = [], "message"
    for line in response.iter_lines():
        if line.startswith("event:"):
            event = line[len("event:"):].strip()
        elif line.startswith("data:"):
            events.append((event, json.loads(line[len("data:"):].strip())))
            event = "message"
    return events


def wait_report(api, location: str, timeout: float = 120):
    """Segue o Asynchronous Request-Reply até o 303 (ou falha) e devolve a última resposta."""
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = api.get(location, follow_redirects=False)
        if response.status_code != 200 or response.json()["state"] == "failed":
            return response
        time.sleep(1)
    raise AssertionError(f"relatório não terminou em {timeout} s")
