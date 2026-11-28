"""F4 Extrair dados do pedido: POST /tickets/extraction (síncrono na v1)."""

import pytest

CASES = [
    # O caso que separa o large do mini: a nota fiscal aparece antes do pedido.
    ("TK-00002", "Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065. "
                 "Meu fone de ouvido bluetooth chegou assim.", "#605065", "fone de ouvido bluetooth"),
    ("TK-00042", "Meu pedido #481516 não chegou e já passou do prazo, urgente", "#481516", None),
    ("TK-90004", "Quero devolver a air fryer, não gostei", None, "air fryer"),
    ("TK-90005", "Gostaria de saber o horário de atendimento", None, None),
]


@pytest.mark.parametrize("ticket_id,text,order_number,product", CASES)
def test_extracts_order_data(api, ticket_id, text, order_number, product):
    response = api.post("/tickets/extraction", json={"ticket_id": ticket_id, "text": text})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"ticket_id": ticket_id, "order_number": order_number, "product": product}


def test_rejects_missing_ticket_id(api):
    response = api.post("/tickets/extraction", json={"text": "Pedido #605065"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "ticket_id"]
    assert detail[0]["type"] == "missing"
