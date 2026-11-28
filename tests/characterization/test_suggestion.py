"""F2 Sugerir resposta: POST /tickets/reply-suggestion.

Contrato da main (ADR 0003): streaming SSE. O texto completo, juntando os trechos, é o mesmo
fixado na v1-coupled (golden), e o stream termina com `event: end`.
"""

from conftest import golden, read_sse


def test_streams_reply_suggestion(api):
    expected = golden("suggestion_TK-00042.json")
    with api.stream("POST", "/tickets/reply-suggestion", json={
        "ticket_id": "TK-00042",
        "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente",
    }) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = read_sse(response)
    chunks = [data["chunk"] for event, data in events if event == "message"]
    assert len(chunks) > 1
    assert {"ticket_id": "TK-00042", "suggestion": "".join(chunks)} == expected
    assert events[-1] == ("end", {"ticket_id": "TK-00042"})


def test_rejects_invalid_body(api):
    response = api.post("/tickets/reply-suggestion", content="não é json",
                        headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "json_invalid"
