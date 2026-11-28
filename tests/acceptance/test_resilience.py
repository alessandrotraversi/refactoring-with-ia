"""Fallback técnico, fallback com modelo fraco e timeouts (ADR 0004, tabelas do README)."""

import time

import pytest

from conftest import LARGE, MAX_ATTEMPTS_PER_DESTINATION, MINI, TICKET, read_sse_timed, wait_report

ONE_DAY = {"start": "2026-08-01", "end": "2026-08-01"}
# feature -> (task no provider, provider primário)
PRIMARY = {"classify": "openai", "extract": "openai", "suggest": "anthropic", "topics": "anthropic"}
OTHER = {"openai": "anthropic", "anthropic": "openai"}


def call_feature(api, task: str):
    """Chama a feature pela borda e devolve (status, corpo legível)."""
    if task == "classify":
        r = api.post("/tickets/classification", json=TICKET)
        return r.status_code, r.json()
    if task == "extract":
        r = api.post("/tickets/extraction", json=TICKET)
        return r.status_code, r.json()
    if task == "suggest":
        with api.stream("POST", "/tickets/reply-suggestion", json=TICKET) as r:
            if r.status_code != 200:
                r.read()
                return r.status_code, r.json()
            events = read_sse_timed(r)
        return 200, events
    r = api.post("/reports/topics", json=ONE_DAY)
    assert r.status_code == 202
    status = wait_report(api, r.headers["location"])
    if status.status_code == 303:
        return 200, api.get(status.headers["location"]).json()
    return status.status_code, status.json()


@pytest.mark.parametrize("task", ["classify", "extract", "suggest", "topics"])
def test_primary_down_falls_back_to_equivalent_on_other_provider(api, provider, task):
    primary = PRIMARY[task]
    provider.fail(primary, "error_500")
    status, body = call_feature(api, task)
    assert status == 200
    if task == "suggest":
        assert body[-1][1] == "end"
    calls = provider.calls(task)
    attempts = [c for c in calls if c["model"] == LARGE[primary]]
    assert 1 <= len(attempts) <= MAX_ATTEMPTS_PER_DESTINATION
    assert all(c["status"] == 500 for c in attempts)
    assert calls[len(attempts)]["model"] == LARGE[OTHER[primary]]
    assert calls[len(attempts)]["status"] == 200
    assert calls[: len(attempts)] == attempts  # primário primeiro, depois o equivalente


def both_large_down(provider):
    provider.fail("openai", "error_500", LARGE["openai"])
    provider.fail("anthropic", "error_500", LARGE["anthropic"])


def test_both_large_down_f1_answers_with_mini(api, provider):
    both_large_down(provider)
    status, body = call_feature(api, "classify")
    assert (status, body) == (200, {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"})
    assert provider.calls("classify")[-1]["model"] in MINI.values()


def test_both_large_down_f2_streams_shorter_mini_text(api, provider):
    both_large_down(provider)
    status, events = call_feature(api, "suggest")
    assert status == 200
    assert events[-1][1:] == ("end", {"ticket_id": "TK-00042"})
    text = "".join(d["chunk"] for _, e, d in events if e == "message")
    assert 500 < len(text) < 1500  # o mini gera ~1.000 caracteres; o large, ~2.400
    assert provider.calls("suggest")[-1]["model"] in MINI.values()


def test_both_large_down_f3_report_done_with_mini(api, provider):
    both_large_down(provider)
    status, body = call_feature(api, "topics")
    assert status == 200
    assert body["total_tickets"] == 137
    assert provider.calls("topics")[-1]["model"] in MINI.values()


def test_both_large_down_f4_fails_explicitly_without_mini(api, provider):
    both_large_down(provider)
    start = time.monotonic()
    status, body = call_feature(api, "extract")
    assert status == 503
    assert body["detail"]
    assert time.monotonic() - start <= 15
    assert not [c for c in provider.calls("extract") if c["model"] in MINI.values()]


def test_f3_with_both_providers_down_fails_with_reason_within_60s(api, provider):
    provider.fail("openai", "error_500")
    provider.fail("anthropic", "error_500")
    start = time.monotonic()
    response = api.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-31"})
    assert response.status_code == 202
    status = wait_report(api, response.headers["location"], timeout=70)
    assert time.monotonic() - start <= 60
    assert status.status_code == 200
    assert status.json()["state"] == "failed"
    assert status.json()["reason"]


def test_f1_with_primary_in_timeout_answers_within_15s(api, provider):
    provider.fail("openai", "timeout")
    start = time.monotonic()
    response = api.post("/tickets/classification", json=TICKET)
    assert time.monotonic() - start <= 15
    assert response.status_code in (200, 503)
    assert response.status_code == 200  # política declarada: fallback para o outro provider


def test_f1_with_everything_in_timeout_fails_explicitly_within_15s(api, provider):
    provider.fail("openai", "timeout")
    provider.fail("anthropic", "timeout")
    start = time.monotonic()
    response = api.post("/tickets/classification", json=TICKET)
    assert time.monotonic() - start <= 15
    assert response.status_code == 503


def test_f2_midstream_error_reaches_client_as_error_event(api, provider):
    provider.fail("anthropic", "midstream_error", LARGE["anthropic"])
    with api.stream("POST", "/tickets/reply-suggestion", json=TICKET) as response:
        assert response.status_code == 200
        events = read_sse_timed(response)
    assert events[0][1] == "message"
    assert events[-1][1:] == ("error", {"ticket_id": "TK-00042", "message": "A geração foi interrompida"})
