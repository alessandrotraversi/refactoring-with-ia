"""F3 Relatório de temas: POST /reports/topics.

Contrato da main (ADR 0003): Asynchronous Request-Reply. O relatório obtido no fim é o mesmo
fixado na v1-coupled (golden) para o mesmo período.
"""

from conftest import golden, wait_report


def start(api, period):
    response = api.post("/reports/topics", json=period)
    assert response.status_code == 202
    assert response.headers["location"].startswith("/reports/topics/status/")
    assert int(response.headers["retry-after"]) > 0
    return response.headers["location"]


def test_reports_topics_for_one_day(api):
    expected = golden("report_2026-08-01.json")
    status = wait_report(api, start(api, {"start": "2026-08-01", "end": "2026-08-01"}))
    assert status.status_code == 303
    response = api.get(status.headers["location"])
    assert response.status_code == 200
    body = response.json()
    assert body == expected
    assert body["total_tickets"] == sum(t["count"] for t in body["topics"])


def test_reports_empty_period(api):
    status = wait_report(api, start(api, {"start": "2026-09-01", "end": "2026-09-30"}))
    assert status.status_code == 303
    response = api.get(status.headers["location"])
    assert response.json() == {"start": "2026-09-01", "end": "2026-09-30", "total_tickets": 0, "topics": []}


def test_unknown_report_is_404(api):
    assert api.get("/reports/topics/status/nao-existe").status_code == 404
    assert api.get("/reports/topics/nao-existe").status_code == 404


def test_rejects_start_after_end(api):
    response = api.post("/reports/topics", json={"start": "2026-08-31", "end": "2026-08-01"})
    assert response.status_code == 422
    assert response.json() == {"detail": "A data inicial é posterior à data final"}


def test_rejects_invalid_date(api):
    response = api.post("/reports/topics", json={"start": "2026-13-01", "end": "2026-08-01"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "start"]
