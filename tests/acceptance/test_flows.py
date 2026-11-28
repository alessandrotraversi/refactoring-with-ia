"""Requisitos de experiência no modo normal, medidos pela borda."""

import time

from conftest import TICKET, read_sse_timed, wait_report


def test_f1_completes_within_3s(api, provider):
    start = time.monotonic()
    response = api.post("/tickets/classification", json=TICKET)
    elapsed = time.monotonic() - start
    assert response.status_code == 200
    assert response.json() == {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}
    assert elapsed <= 3


def test_f4_is_synchronous(api, provider):
    response = api.post("/tickets/extraction", json=TICKET)
    assert response.status_code == 200
    assert response.json() == {"ticket_id": "TK-00042", "order_number": "#481516", "product": None}


def test_f2_first_chunk_within_1_5s_and_before_half_of_total(api, provider):
    start = time.monotonic()
    with api.stream("POST", "/tickets/reply-suggestion", json=TICKET) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = read_sse_timed(response)
    total = time.monotonic() - start
    first_chunk_at = next(t for t, event, _ in events if event == "message")
    assert first_chunk_at <= 1.5
    assert first_chunk_at < total / 2
    assert events[-1][1:] == ("end", {"ticket_id": "TK-00042"})
    assert len("".join(d["chunk"] for _, e, d in events if e == "message")) > 2000


def test_f3_month_accepted_within_1s_and_report_available_later(api, provider):
    start = time.monotonic()
    response = api.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-31"})
    assert time.monotonic() - start <= 1
    assert response.status_code == 202
    assert response.headers["retry-after"]
    location = response.headers["location"]

    first = api.get(location)
    assert first.status_code == 200
    assert first.json()["state"] in ("pending", "running")
    assert first.json()["progress"].endswith("/5000")

    status = wait_report(api, location)
    assert status.status_code == 303
    report = api.get(status.headers["location"])
    assert report.status_code == 200
    body = report.json()
    assert body["total_tickets"] == 5000
    assert sum(t["count"] for t in body["topics"]) == 5000
    topics_calls = provider.calls("topics")
    assert len(topics_calls) == 34  # ceil(5000 / 150) lotes
    assert all(c["status"] == 200 for c in topics_calls)
