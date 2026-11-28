"""F2 Sugerir resposta: POST /tickets/reply-suggestion (síncrono na v1, JSON no fim)."""

from conftest import golden


def test_suggests_reply(api):
    expected = golden("suggestion_TK-00042.json")
    response = api.post("/tickets/reply-suggestion", json={
        "ticket_id": "TK-00042",
        "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente",
    })
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body == expected
    # A sugestão do modelo large é longa (o mini gera menos da metade do texto).
    assert len(body["suggestion"]) > 2000


def test_rejects_invalid_body(api):
    response = api.post("/tickets/reply-suggestion", content="não é json",
                        headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "json_invalid"
