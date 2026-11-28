# 0008. Features dependem de portas; um único adaptador fala com o gateway, montado só no ponto de composição

- Status: aceita
- Data: 2026-11-28
- Nível: software

## Contexto

Na v1 as features importavam `llm` (SDKs) e `config` (chaves, modelos), dois concretos na zona de dor (D 0,80 e 1,00). Mesmo com o gateway, se as features importassem o cliente HTTP do gateway, a troca de protocolo, timeout ou SDK voltaria a atravessar todas elas. O piloto (ver `docs/refactoring-plan.md`) mostrou ainda que um `config` compartilhado vira o novo hub (Ca 6 → 7).

## Opções consideradas

1. Features chamam o SDK do gateway diretamente.
2. Um módulo utilitário compartilhado (como o `llm` da v1) apontado para o gateway.
3. **Portas e adaptadores**: features recebem abstrações (`typing.Protocol`) no construtor; implementações concretas em `adapters/`; o ambiente é lido e as peças montadas só em `main.py`.

## Decisão

Opção 3.

- `ports.py`: `LLMGateway` (`complete`, `stream`, com o orçamento de latência da feature como argumento), `TicketSource`, `ReportJobStore` e o erro da porta `LLMUnavailable`.
- `adapters/gateway.py` (**único** componente que chama o gateway, via SDK `openai` assíncrono, `max_retries=0`): traduz erros do SDK em `LLMUnavailable`.
- `adapters/tickets_file.py` (JSONL) e `adapters/memory_jobs.py` (estado do relatório).
- Features (`classification`, `suggestion`, `extraction`, `report`) importam só `ports` e `schemas`; cada uma declara sua capacidade lógica e seu `TIMEOUT_S`.
- `main.py` é o ponto de composição: lê `GATEWAY_URL`, `GATEWAY_API_KEY`, `TICKETS_FILE`, instancia os adaptadores e injeta nas features; também traduz erros de domínio para HTTP (502, 422, 503) e formata o SSE.

## Consequências

- Trocar o cliente do gateway (outro SDK, httpx puro, outro gateway compatível) muda um arquivo.
- Features ficam testáveis com dublês da porta sem rede.
- Mais arquivos e uma indireção a mais para quem lê o código pela primeira vez.

## Evidência

```bash
grep -rln "adapters" app/helpdesk --include=*.py | grep -v adapters/   # só main.py
grep -rn "^from\|^import" app/helpdesk/{classification,suggestion,extraction,report}.py
```

`metrics/results/main.csv`: `adapters.gateway` com Ca = 1 (só `main`); features com Ce = 2 (`ports`, `schemas`).
