# 0007. Aceitar dois providers sob contrato, todo acesso via gateway, com teto mensal de gasto de IA no helpdesk

- Status: aceita
- Data: 2026-11-28
- Nível: corporativa

## Contexto

Na última instabilidade de um provider, metade do helpdesk parou (cenário; Diagnóstico, dor 3), e a conta "chegou" três meses depois sem que ninguém soubesse quanto cada uso custava (o relatório órfão sozinho custa ~US$ 0,85 por pedido abandonado). Essas são decisões de empresa: com quem temos contrato, quanto aceitamos gastar e quem pode chamar um modelo.

Estimativa de gasto mensal com os preços do provider (5.000 tickets/mês, cada um com F1 + F4 + uma F2, e 4 relatórios do mês):

| item | custo unitário | mês |
|---|---|---|
| F1 classificar (`gpt-fake-large`) | US$ 0,00022 | US$ 1,10 |
| F4 extrair (`gpt-fake-large`) | US$ 0,00026 | US$ 1,30 |
| F2 sugerir (`claude-fake-large`) | US$ 0,0093 | US$ 46,50 |
| F3 relatório do mês (`claude-fake-large`) | US$ 0,85 | US$ 3,40 |
| **total** | | **≈ US$ 52** |

## Opções consideradas

1. Cada time escolhe provider e paga na própria conta.
2. Um único provider homologado.
3. **Dois providers homologados (OpenAI e Anthropic), acesso só pelo AI Gateway corporativo, com teto mensal por aplicação.**

## Decisão

Opção 3:

- providers aceitos: **OpenAI e Anthropic**. Ter dois é o que torna possível o fallback técnico (ADR 0004); um único provider deixaria a empresa refém da disponibilidade dele;
- nenhuma aplicação recebe chave de provider: o acesso é pelo gateway, com chave virtual por aplicação (ADR 0001, 0005);
- teto do helpdesk: **US$ 100 a cada 30 dias** (~2× o gasto esperado), aplicado na chave `helpdesk-app`; ultrapassar exige decisão de quem é dono do orçamento, não um deploy.

## Consequências

- Ao atingir o teto, as features de IA do helpdesk passam a responder 503 até a renovação ou um aumento aprovado: preferimos parar a IA a gastar sem limite.
- Incluir um terceiro provider passa por esta decisão (contrato, dados), não por um PR.

## Evidência

`gateway/keys.yaml` (`helpdesk-app`: `max_budget: 100`, `budget_duration: 30d`) e
`curl -s "localhost:4000/key/info?key=$HELPDESK_GATEWAY_KEY" -H "Authorization: Bearer $LITELLM_MASTER_KEY" | jq '.info | {spend, max_budget, budget_duration}'`.
