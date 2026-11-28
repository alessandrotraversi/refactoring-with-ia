"""F1 Classificar ticket: POST /tickets/classification (síncrono na v1)."""

import pytest

CASES = [
    ("TK-00042", "Meu pedido #481516 não chegou e já passou do prazo, urgente", "delivery", "high"),
    ("TK-00002", "Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065.",
     "product_defect", "medium"),
    ("TK-90001", "Fui cobrado duas vezes no cartão pelo pedido #123456", "payment", "high"),
    ("TK-90002", "Quero trocar a calça jeans por outro tamanho", "exchange_return", "medium"),
    ("TK-90003", "Gostaria de saber como uso meu cupom de desconto", "other", "low"),
]


@pytest.mark.parametrize("ticket_id,text,category,priority", CASES)
def test_classifies_ticket(api, ticket_id, text, category, priority):
    response = api.post("/tickets/classification", json={"ticket_id": ticket_id, "text": text})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"ticket_id": ticket_id, "category": category, "priority": priority}


def test_rejects_missing_text(api):
    response = api.post("/tickets/classification", json={"ticket_id": "TK-1"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "text"]
    assert detail[0]["type"] == "missing"


def test_rejects_empty_text(api):
    response = api.post("/tickets/classification", json={"ticket_id": "TK-1", "text": ""})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "text"]
    assert detail[0]["type"] == "string_too_short"
