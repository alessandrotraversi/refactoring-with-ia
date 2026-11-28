"""Governança no gateway (ADR 0005): recusas acontecem antes do provider."""

import httpx
import pytest

from conftest import GATEWAY_URL

MASTER = {"Authorization": "Bearer sk-gateway-master-0001"}
BODY = {"model": "helpdesk-classify", "messages": [{"role": "user", "content": "TASK: classify\nFui cobrado duas vezes"}]}


@pytest.fixture()
def gateway():
    with httpx.Client(base_url=GATEWAY_URL, timeout=30) as client:
        yield client


def ask(gateway, key):
    return gateway.post("/v1/chat/completions", json=BODY, headers={"Authorization": f"Bearer {key}"})


def test_budget_refusal_does_not_reach_provider(gateway, provider):
    gateway.post("/key/sk-demo-budget-0001/reset_spend", json={"reset_to": 0}, headers=MASTER).raise_for_status()
    assert ask(gateway, "sk-demo-budget-0001").status_code == 200
    before = len(provider.calls())
    refused = ask(gateway, "sk-demo-budget-0001")
    assert refused.status_code in (400, 429)
    assert "budget" in refused.text.lower()
    assert len(provider.calls()) == before


def test_rate_limit_refusal_does_not_reach_provider(gateway, provider):
    statuses = [ask(gateway, "sk-demo-rpm-0001").status_code for _ in range(4)]
    assert 429 in statuses
    assert len(provider.calls()) == statuses.count(200)


def test_app_key_only_sees_logical_capabilities(gateway, provider):
    response = gateway.post("/v1/chat/completions", headers={"Authorization": "Bearer sk-helpdesk-app-0001"},
                            json={**BODY, "model": "openai/gpt-fake-large"})
    assert response.status_code in (400, 401, 403)
    assert provider.calls() == []
