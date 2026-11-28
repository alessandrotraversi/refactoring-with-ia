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
