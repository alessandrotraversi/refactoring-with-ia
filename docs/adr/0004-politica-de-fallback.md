# 0004. Política de resiliência: timeout, retry com backoff e fallback técnico em todas as capacidades; modelo fraco só onde a resposta pior ainda serve

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

Diagnóstico, dor 3: com um provider em `error_500` a feature caía mesmo com o large equivalente saudável no outro provider; com o provider em `timeout`, os padrões dos SDKs (600 s de timeout, 2 retries, até ~30 min por chamada) contra os 30 s da borda prenderam 40 threads e pararam o helpdesk inteiro.

Comparação direta no provider, mesma entrada nos quatro modelos (README, "Reconhecimento"):

| tarefa | large (gpt = claude) | mini (gpt = claude) |
|---|---|---|
| classify | `product_defect` / `medium` | **idêntico** |
| topics (150 tickets) | 15 temas, 361 tokens | **idêntico** |
| suggest | 2.451 caracteres, mesma abertura e passos | **1.101 caracteres**: mesma abertura e passos, sem os reforços |
| extract | `#605065`, `fone de ouvido bluetooth` | **`#530720` (a nota fiscal), `null`** |

## Opções consideradas

Onde: (a) na aplicação, (b) no gateway, (c) dividido. Política de modelo fraco: (1) mini para todas, (2) nenhuma, (3) decisão por feature.

## Decisão

### Onde mora cada mecanismo

| mecanismo | onde | configuração |
|---|---|---|
| timeout por tentativa | gateway | `timeout` / `stream_timeout` por deployment em `gateway/config.yaml` |
| retry limitado com backoff | gateway (router do LiteLLM) | `retry_policy`: 5xx e 429 → 2 retries; timeout → 0 retries. Backoff exponencial com jitter (~0,8 s, ~1,7 s), respeitando `Retry-After` do 429 |
| fallback técnico | gateway | `fallbacks`: `X` → `X-backup` (large do outro provider) |
| fallback com modelo fraco | gateway | `X-weak` na lista de fallback só onde aceito |
| orçamento de latência da feature | aplicação | `TIMEOUT_S` de cada feature (SDK com `max_retries=0`), erro 503 explícito |
| erro no meio do stream | aplicação | `event: error` (F2) |
| falha de tarefa assíncrona | aplicação | fail-fast + `failed` com motivo (F3) |

Retries existem **só** no router do gateway: `max_retries=0` no SDK da aplicação e `litellm_settings.max_retries: 0` no cliente interno do LiteLLM. Sem isso, 3 (SDK) × 3 (gateway) = 9 tentativas por destino.

**Número máximo de tentativas por destino: 3** (1 + 2 retries) para `500`/`429`; **1** para timeout. Vale para primário, fallback técnico e modelo fraco. Cooldown desligado (`disable_cooldowns: true`): toda requisição percorre a cadeia, o que torna o comportamento previsível e conferível no `/admin/calls`.

### Modelo fraco, feature por feature

A pergunta: *uma resposta pior é melhor que nenhuma resposta, para quem consome esta feature?*

- **F1 Classificar: aceita mini.** Evidência: o mini dá **exatamente a mesma** classificação (mesma regra de categoria/prioridade) em ~0,39 s, ~16× mais barato. Sem nenhum large, o cliente ainda recebe a confirmação. Resposta: `200` com a mesma forma.
- **F2 Sugerir: aceita mini.** Evidência: o mini gera o mesmo começo (abertura e os passos da categoria), com ~45% do tamanho (1.101 vs 2.451 caracteres). Quem consome é um atendente que **lê e edita** antes de enviar: um rascunho mais curto é melhor que uma tela vazia, e o erro de qualidade é visível e corrigível por um humano. Resposta: `200` em streaming, texto mais curto.
- **F3 Relatório: aceita mini.** Evidência: saída **idêntica** à do large para o mesmo lote; mês inteiro no mini custaria ~US$ 0,04 em vez de ~US$ 0,85. Resposta: relatório completo pelo mesmo fluxo 202/303.
- **F4 Extrair: recusa mini, falha explícita.** Evidência: no ticket com nota fiscal antes do pedido, o mini devolve `#530720` (a nota fiscal) e `product: null`, um resultado **com formato válido e conteúdo errado**: passa na validação `^#\d{6}$` e dispararia uma troca errada (frete, estoque, cliente) numa automação sem revisão humana. Resposta: **`503`** `{"detail": "Nenhum modelo disponível para esta feature", "reason": ...}`, para a automação mandar o ticket para tratamento manual.

### Tabela de fallback (sem nenhum modelo large disponível)

| feature | o que acontece | status |
|---|---|---|
| F1 | responde com `gpt-fake-mini` (mesma classificação) | `200` |
| F2 | stream com o texto do `gpt-fake-mini` (mais curto) e `event: end` | `200` (`text/event-stream`) |
| F3 | relatório gerado com `gpt-fake-mini` (idêntico), via 202 → 303 | `202`, depois `303`/`200` |
| F4 | falha explícita, nenhuma chamada a mini | `503` |

## Consequências

- Com um provider inteiro fora, nenhuma feature para: todas caem no large equivalente do outro provider.
- O pior tempo de cada feature síncrona fica limitado e abaixo de 15 s (F1: 12 s; F4: 8 s), sempre antes do 504 da borda.
- Em falha total, cada destino ainda recebe até 3 tentativas: o provider vê até 9 chamadas por requisição da F1/F2/F3 e 6 da F4. É o custo de não ter circuit breaker (fora de escopo).
- A qualidade da F2 degrada de forma visível (texto mais curto); não há sinalização ao atendente de que veio do mini (melhoria futura: header com o modelo).

## Evidência

```text
# gpt-fake-large em error_500, F1 (/admin/calls, ordem cronológica)
15:32:55.060 openai    gpt-fake-large    classify 500
15:32:55.854 openai    gpt-fake-large    classify 500
15:32:57.553 openai    gpt-fake-large    classify 500
15:33:00.025 anthropic claude-fake-large classify 200

# os dois large em error_500, F1 → mini; F4 → 503 sem mini
gpt-fake-large ×3 (500), claude-fake-large ×3 (500), gpt-fake-mini (200)      → F1 200
gpt-fake-large ×3 (500), claude-fake-large ×3 (500)                           → F4 503

# OpenAI em timeout, F1: 1 tentativa de 4 s e fallback
openai gpt-fake-large 504 (abandonada em 4 s) → anthropic claude-fake-large 200   (5,1 s pela borda)
```

Automatizado em `tests/acceptance/test_resilience.py` (primário em `error_500` nas 4 features, os quatro casos da tabela de fallback, timeouts e `midstream_error`).
