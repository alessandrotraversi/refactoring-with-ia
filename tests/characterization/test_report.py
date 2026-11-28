"""F3 Relatório de temas: POST /reports/topics (síncrono na v1).

A v1 não consegue entregar o mês inteiro pela borda (504 em 30 s, ver Diagnóstico).
O comportamento fixado aqui é o de um período que cabe na paciência da borda: um dia.
"""

from conftest import golden


def test_reports_topics_for_one_day(api):
    expected = golden("report_2026-08-01.json")
    response = api.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-01"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body == expected
    assert body["total_tickets"] == sum(t["count"] for t in body["topics"])


def test_reports_empty_period(api):
    response = api.post("/reports/topics", json={"start": "2026-09-01", "end": "2026-09-30"})
    assert response.status_code == 200
    assert response.json() == {"start": "2026-09-01", "end": "2026-09-30", "total_tickets": 0, "topics": []}


def test_rejects_start_after_end(api):
    response = api.post("/reports/topics", json={"start": "2026-08-31", "end": "2026-08-01"})
    assert response.status_code == 422
    assert response.json() == {"detail": "A data inicial é posterior à data final"}


def test_rejects_invalid_date(api):
    response = api.post("/reports/topics", json={"start": "2026-13-01", "end": "2026-08-01"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "start"]
