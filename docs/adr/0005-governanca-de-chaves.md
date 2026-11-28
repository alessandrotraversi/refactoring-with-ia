# 0005. Governar o uso de IA no gateway com chaves virtuais, orçamento e limite de requisições

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

Na v1 a aplicação usava as chaves dos providers diretamente: não havia como limitar gasto nem volume, e um bug (ou um relatório pedido em loop: cada pedido do mês custa ~US$ 0,85 no large) gastaria sem teto. O teto mensal é decisão corporativa (ADR 0007); aqui decidimos como aplicá-lo.

## Opções consideradas

1. Contadores de custo/requisição na aplicação.
2. **Chaves virtuais do gateway**, com `max_budget`/`budget_duration` e `rpm_limit` por chave, declaradas num arquivo versionado e criadas automaticamente.
3. Limites só na conta dos providers (não granular por consumidor e reage tarde).

## Decisão

Opção 2. As chaves são declaradas em `gateway/keys.yaml` e criadas (ou atualizadas) pelo `gateway/bootstrap_keys.py` a cada start do gateway, **sem passo manual**; o healthcheck do gateway só fica verde depois disso, e a `app` depende dele.

| chave (alias) | quem usa | capacidades | orçamento | limite |
|---|---|---|---|---|
| `helpdesk-app` (`HELPDESK_GATEWAY_KEY`) | a aplicação | as 4 lógicas | US$ 100 a cada 30 dias | 600 req/min |
| `demo-budget` (`DEMO_BUDGET_KEY`) | roteiro de governança | `helpdesk-classify` | US$ 0,0001 | – |
| `demo-rpm` (`DEMO_RPM_KEY`) | roteiro de governança | `helpdesk-classify` | – | 2 req/min |

Para o orçamento funcionar, os preços do provider simulado estão declarados por deployment em `gateway/config.yaml` (sem isso o LiteLLM calcula custo zero e nada estoura). A recusa acontece no gateway, **antes** de qualquer chamada ao provider. A chave de administração (`LITELLM_MASTER_KEY`) fica só no gateway e no roteiro.

## Consequências

- Gasto e volume por consumidor ficam visíveis e limitados num lugar só (`/key/info`).
- O gateway precisa de banco (ADR 0009).
- O gasto é atualizado em cache imediatamente e persistido no banco em lote: um reinício do gateway logo após uma chamada pode perder a última fração de centavo contabilizada.
- Recusas chegam à aplicação como erro do gateway e viram 503 com o motivo (`reason`) nas features síncronas.

## Evidência

Roteiro de governança do README (e `tests/acceptance/test_governance.py`):

```text
demo-budget: 1ª → 200 (gasto US$ 0,0002025); 2ª → 429 "Budget has been exceeded! ... Max budget: 0.0001"
demo-rpm:    1ª e 2ª → 200; 3ª e 4ª → 429 "Rate limit exceeded ... Limit type: requests"
/admin/calls: aumentou só nas chamadas aceitas (1 e depois 3)
```
