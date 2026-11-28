# Helpdesk com IA: da integração frágil à arquitetura resiliente

O enunciado original está em [`docs/enunciado.md`](docs/enunciado.md). Marcos no git: tag `v1-coupled` (aplicação recebida + caracterização), tag `v2-decoupled` (refatorada, atrás do gateway, mesmo comportamento) e branch `main` (modos de execução decididos, resiliência e governança).

## Visão geral

O helpdesk (FastAPI) não conhece mais providers, modelos nem chaves: cada feature pede uma **capacidade lógica** (`helpdesk-classify`, `helpdesk-suggest`, `helpdesk-topics`, `helpdesk-extract`) a um **AI Gateway self-hosted** (LiteLLM Proxy, serviço `gateway`), com uma chave virtual própria. O gateway decide o modelo físico, guarda as chaves dos providers, aplica timeout, retry com backoff, fallback e governança (orçamento e limite por chave). Dentro da aplicação, as features dependem de portas (`ports.py`); o único componente que chama o gateway é `app/helpdesk/adapters/gateway.py`, montado só no ponto de composição (`main.py`). Cada feature roda no modo que o contrato pede: **F1 e F4 síncronas** com timeout explícito, **F2 em streaming SSE** (primeiro trecho em ~0,8 s) e **F3 assíncrona** (Asynchronous Request-Reply: 202 → status → 303).

Quando um provider cai, a feature correspondente continua respondendo: o gateway tenta o primário até 3 vezes (500/429, com backoff) ou 1 vez (timeout) e passa ao modelo large equivalente do outro provider. Se os dois modelos large caem, F1, F2 e F3 respondem com o modelo mini (mesma saída na F1 e F3; texto mais curto na F2) e a F4 falha explicitamente com 503, porque o mini extrai o número errado e a automação não tem revisão humana. Nenhum caminho deixa a borda chegar ao 504: as features síncronas desistem em até 14 s, a F2 envia `event: error` se o stream quebra no meio e a F3 marca a tarefa como `failed` com motivo.

```
cliente → edge (nginx, 30 s) → app (FastAPI) → gateway (LiteLLM) → provider-fake (openai | anthropic)
                                                   └→ gateway-db (PostgreSQL: chaves, orçamento, gasto)
```

## Como rodar

```bash
cp .env.example .env
docker compose up -d --build --wait      # sobe provider-fake, gateway-db, gateway, app e edge
curl -s localhost:8000/health            # 200
```

Testes (rodam num container `python:3.12-slim` contra o ambiente no ar; só precisam de Docker):

```bash
./tests/run.sh tests/characterization    # caracterização (~40 s)
./tests/run.sh tests/acceptance          # aceite da main: fluxos, fallback, governança (~3,5 min)
```

A suíte de caracterização é a mesma nas tags `v1-coupled` e `v2-decoupled` (`git diff v1-coupled v2-decoupled -- tests/characterization/` vazio). Na `main` ela foi atualizada para o contrato novo da F2 (SSE) e da F3 (202/303), comparando o resultado final com os mesmos golden files da v1.

Métrica de acoplamento (só biblioteca padrão, Python ≥ 3.9):

```bash
python3 metrics/coupling.py app/helpdesk main                       # grava metrics/results/main.csv e main.svg

git worktree add ../v1 v1-coupled                                   # medir uma tag
python3 metrics/coupling.py ../v1/app/helpdesk v1-coupled
git worktree remove ../v1
```

Portas publicadas no host: `8000` (borda, a entrada oficial), `8090` (provider-fake e `/admin`), `4000` (gateway, usado só pelo roteiro de governança).

## Métrica

| | gráfico | CSV | zona de dor |
|---|---|---|---|
| v1-coupled | [v1-coupled.svg](metrics/results/v1-coupled.svg) | [v1-coupled.csv](metrics/results/v1-coupled.csv) | `config` (D 1,00), `llm` (D 0,80), `schemas` (D 1,00) |
| v2-decoupled | [v2-decoupled.svg](metrics/results/v2-decoupled.svg) | [v2-decoupled.csv](metrics/results/v2-decoupled.csv) | `schemas` (exceção declarada) |
| main | [main.svg](metrics/results/main.svg) | [main.csv](metrics/results/main.csv) | `schemas` (exceção declarada) |

Leitura:

- **v1**: tudo concreto (A = 0). `config` (Ca 6) e `llm` (Ca 4) estão no canto da dor: estáveis por posição, porque todas as features dependem deles, e ao mesmo tempo carregam o que mais muda (modelo físico, chave, SDK, provider). As features (I 0,75-0,80) dependem desses concretos.
- **v2**: `config` e `llm` **deixaram de existir**. O que eles carregavam foi para o gateway (modelo, chave, provider) e para o ponto de composição (URL e chave do gateway, injetadas). Nasceu `ports` exatamente na Main Sequence (A 1,00, I 0,00, D 0,00), e as features passaram a depender só de `ports` e `schemas` (I 0,67, D 0,33). Os adaptadores (`adapters.gateway`, `adapters.tickets_file`) ficam em I 0,50 com Ca 1 (só `main`).
- **main**: os modos de execução não pioraram a estrutura. `ports` ganhou `ReportJobStore` e o erro `LLMUnavailable` (A 0,75, I 0,11, D 0,14) e passou a importar `schemas`; entrou `adapters.memory_jobs` (I 0,67). Features continuam em I 0,67, D 0,33.
- O D das features subiu de 0,25 para 0,33 entre v1 e v2: ficaram menos instáveis porque pararam de importar concretos. Por isso o critério de pronto do plano é estrutural (quem importa o quê), e não "baixar o D de todo mundo".
- **Exceção declarada** ([ADR 0006](docs/adr/0006-leitura-da-metrica.md)): `schemas` (Ca 7, Ce 0, A 0) contém só tipos de valor do contrato HTTP e erros de domínio, sem lógica nem I/O; é estável por natureza. O componente que chama o gateway e os de feature não são exceção e não estão na zona.
- **Componente que chama o gateway**: `app/helpdesk/adapters/gateway.py` (`adapters.gateway`). Nenhuma feature o importa; só `main.py`.

Plano, piloto, revisão e handoff para o agente: [`docs/refactoring-plan.md`](docs/refactoring-plan.md).

## Tabela de capacidades

Configuração em [`gateway/config.yaml`](gateway/config.yaml). Máximo de tentativas por destino: **3** para erro 500/429 (1 + 2 retries, backoff exponencial com jitter, ~0,8 s e ~1,7 s; respeita `Retry-After`) e **1** para timeout. Retries só no gateway (SDK da aplicação e cliente interno do LiteLLM com `max_retries: 0`).

| capacidade lógica | feature | modelo primário | fallback técnico | política com modelo fraco | timeout por tentativa | tentativas máx. por destino (500/429 · timeout) |
|---|---|---|---|---|---|---|
| `helpdesk-classify` | F1 Classificar | `gpt-fake-large` | `claude-fake-large` | **aceita** → `gpt-fake-mini` | 4 s | primário 3 · 1; fallback 3 · 1; fraco 3 · 1 |
| `helpdesk-suggest` | F2 Sugerir | `claude-fake-large` | `gpt-fake-large` | **aceita** → `gpt-fake-mini` | 5 s sem bytes (stream) | primário 3 · 1; fallback 3 · 1; fraco 3 · 1 |
| `helpdesk-topics` | F3 Relatório (por lote) | `claude-fake-large` | `gpt-fake-large` | **aceita** → `gpt-fake-mini` | 15 s | primário 3 · 1; fallback 3 · 1; fraco 3 · 1 |
| `helpdesk-extract` | F4 Extrair | `gpt-fake-large` | `claude-fake-large` | **recusa**: falha explícita | 4 s | primário 3 · 1; fallback 3 · 1; fraco: não existe |

Orçamento de latência na aplicação (`TIMEOUT_S` de cada feature): F1 e F4 14 s; F2 20 s sem trecho; F3 55 s por lote.

## Tabela de fallback

Sem nenhum modelo large disponível (por exemplo, `gpt-fake-large` e `claude-fake-large` em `error_500`). Evidência e justificativa no [ADR 0004](docs/adr/0004-politica-de-fallback.md).

| feature | o que acontece | resposta | status |
|---|---|---|---|
| F1 Classificar | 3 tentativas em cada large, depois `gpt-fake-mini` (mesma classificação do large) | `{"ticket_id","category","priority"}` | `200` (~10 s) |
| F2 Sugerir | 3 tentativas em cada large, depois stream do `gpt-fake-mini` (~1.000 caracteres em vez de ~2.400) | trechos `data: {"chunk"}` e `event: end` | `200` `text/event-stream` |
| F3 Relatório | cada lote cai no `gpt-fake-mini` (mesma saída do large) | 202 → status `running` → 303 → relatório completo | `202`, `303`, `200` |
| F4 Extrair | 3 tentativas em cada large; **nenhuma** chamada a mini | `{"detail": "Nenhum modelo disponível para esta feature", "reason": "..."}` | `503` (~10 s) |

Outros cenários de falha:

| cenário | F1 / F4 | F2 | F3 |
|---|---|---|---|
| primário em `error_500` | `200` via large do outro provider | stream normal via outro provider | relatório via outro provider |
| primário em `timeout` | `200` em ~5 s (1 tentativa de 4 s + fallback) | primeiro trecho em ~6 s (5 s + fallback) | lote via outro provider |
| tudo em `timeout` | `503` em ~12 s (F1) / ~8 s (F4) | `503` em ~15 s | `failed` com motivo em < 60 s |
| os dois providers inteiros em `error_500` | `503` | `503` | `failed` com motivo em ~13 s |
| primário em `midstream_error` | – (sem stream: `500` imediato → fallback) | `200` com trechos e `event: error` | – |

## Fluxos

| feature | modo | por quê (resumo do [ADR 0003](docs/adr/0003-modo-de-execucao-por-feature.md)) |
|---|---|---|
| F1 Classificar | síncrono | cliente esperando, ~1,1 s, saída curta e indivisível |
| F2 Sugerir | streaming (SSE) | atendente lê enquanto gera; ~16 s de texto longo |
| F3 Relatório | Asynchronous Request-Reply | ninguém espera; ~50 s mesmo em paralelo, acima dos 30 s da borda |
| F4 Extrair | síncrono | automação consome na hora, ~1,1 s, dois campos que só valem juntos |

**F1 Classificar (síncrono):**

```bash
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200 {"ticket_id":"TK-00042","category":"delivery","priority":"high"}
```

**F2 Sugerir (streaming SSE):**

```bash
curl -N -X POST localhost:8000/tickets/reply-suggestion -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200 Content-Type: text/event-stream
# data: {"chunk": "Olá!"}
# data: {"chunk": " Sin"}
# ...
# event: end
# data: {"ticket_id": "TK-00042"}
#
# Falha no meio (status já enviado):  event: error / data: {"ticket_id": "TK-00042", "message": "A geração foi interrompida"}
# Nenhum destino respondeu antes do primeiro trecho:  503 {"detail": ..., "reason": ...}
```

A resposta sai com `X-Accel-Buffering: no` para o nginx da borda não acumular os trechos.

**F3 Relatório (Asynchronous Request-Reply):**

```bash
curl -s -i -X POST localhost:8000/reports/topics -H "Content-Type: application/json" \
  -d '{"start": "2026-08-01", "end": "2026-08-31"}'
# 202 Accepted
# Location: /reports/topics/status/7f3a9c...
# Retry-After: 5
# {"id":"7f3a9c...","state":"pending","progress":"0/5000"}

curl -s -i localhost:8000/reports/topics/status/7f3a9c...
# 200 {"id":"7f3a9c...","state":"running","progress":"1800/5000"}         (enquanto processa; Retry-After: 5)
# 200 {"id":"7f3a9c...","state":"failed","progress":"0/5000","reason":"..."} (se não conseguir terminar)
# 303 See Other, Location: /reports/topics/7f3a9c...                        (quando pronto, ~1 min)

curl -s localhost:8000/reports/topics/7f3a9c...
# 200 {"start":"2026-08-01","end":"2026-08-31","total_tickets":5000,"topics":[...]}
# (409 se ainda não está pronto; 404 se o id não existe)

# Tudo de uma vez, seguindo o redirect:
L=$(curl -s -D - -o /dev/null -X POST localhost:8000/reports/topics -H "Content-Type: application/json" \
  -d '{"start": "2026-08-01", "end": "2026-08-31"}' | tr -d '\r' | awk '/^[Ll]ocation:/{print $2}')
until [ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8000$L)" != 200 ] || curl -s localhost:8000$L | grep -q failed; do
  curl -s localhost:8000$L; echo; sleep 5; done
curl -sL localhost:8000$L | jq '{total_tickets, topics: (.topics | length)}'
```

**F4 Extrair (síncrono):**

```bash
curl -s -X POST localhost:8000/tickets/extraction -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00002", "text": "Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065."}'
# 200 {"ticket_id":"TK-00002","order_number":"#605065","product":null}
# Sem modelo large disponível: 503 {"detail":"Nenhum modelo disponível para esta feature","reason":"..."}
```

Provocando falhas (ex.: primário da F1 fora):

```bash
curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8090/admin/failures -H "Content-Type: application/json" -d '{"provider": "openai", "model": "gpt-fake-large", "mode": "error_500"}'
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" -d '{"ticket_id": "TK-1", "text": "Fui cobrado duas vezes"}'
curl -s "localhost:8090/admin/calls?last=10" | jq -c 'reverse | .[] | [.provider, .model, .task, .status]'
# ["openai","gpt-fake-large","classify",500] ×3, depois ["anthropic","claude-fake-large","classify",200]
```

## Troca de modelo

Arquivo: [`gateway/config.yaml`](gateway/config.yaml). Cada capacidade é uma entrada `model_name`; o modelo físico é a âncora usada em `litellm_params` (`*gpt-large`, `*gpt-mini`, `*claude-large`, cada uma com URL, chave e preço do provider). Exemplo: passar a F1 do `gpt-fake-large` para o `claude-fake-large`.

1. Em `gateway/config.yaml`, na entrada `- model_name: helpdesk-classify`, trocar
   `litellm_params: {<<: *gpt-large, timeout: 4}` por `litellm_params: {<<: *claude-large, timeout: 4}`.
   (Para ficar no mesmo provider com o modelo barato, use `*gpt-mini`. Em produção, o fallback `helpdesk-classify-backup` deveria passar a ser o outro provider.)
2. Reiniciar **só** o gateway e esperar ele ficar saudável (~15 s):

```bash
docker compose restart gateway && docker compose up -d --wait gateway
```

3. Conferir:

```bash
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" -d '{"ticket_id": "TK-1", "text": "Fui cobrado duas vezes"}'
curl -s "localhost:8090/admin/calls?last=1" | jq -c '.[] | [.provider, .model, .task]'     # ["anthropic","claude-fake-large","classify"]
docker inspect -f '{{.State.StartedAt}}' $(docker compose ps -q app)                      # não mudou: a app não reiniciou
```

## Roteiro de governança

As chaves vêm de [`gateway/keys.yaml`](gateway/keys.yaml) e são criadas automaticamente no start do gateway ([ADR 0005](docs/adr/0005-governanca-de-chaves.md)). O roteiro fala direto com o gateway (`localhost:4000`) usando as chaves de demonstração do `.env.example`.

```bash
set -a; . ./.env; set +a
ask() { curl -s -w '\n-> HTTP %{http_code}\n' -X POST localhost:4000/v1/chat/completions \
  -H "Authorization: Bearer $1" -H "Content-Type: application/json" \
  -d '{"model": "helpdesk-classify", "messages": [{"role": "user", "content": "TASK: classify\nFui cobrado duas vezes"}]}' | cut -c1-200; }
calls() { curl -s "localhost:8090/admin/calls?last=5000" | jq length; }

curl -s -X POST localhost:8090/admin/reset > /dev/null
# deixa o roteiro repetível: zera o gasto da chave de orçamento
curl -s -X POST localhost:4000/key/$DEMO_BUDGET_KEY/reset_spend -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
  -H "Content-Type: application/json" -d '{"reset_to": 0}' > /dev/null

# 1) Orçamento: demo-budget tem max_budget US$ 0,0001; esta classificação custa ~US$ 0,000135
ask $DEMO_BUDGET_KEY          # HTTP 200 (o gasto passa do orçamento)
calls                         # 1
ask $DEMO_BUDGET_KEY          # HTTP 429 "Budget has been exceeded! ... Max budget: 0.0001"
calls                         # 1  (a recusa não chegou ao provider)

# 2) Limite de requisições: demo-rpm tem rpm_limit 2
ask $DEMO_RPM_KEY             # HTTP 200
ask $DEMO_RPM_KEY             # HTTP 200
calls                         # 3
ask $DEMO_RPM_KEY             # HTTP 429 "Rate limit exceeded ... Limit type: requests."
calls                         # 3  (a recusa não chegou ao provider)
```

Se o passo 2 for repetido dentro do mesmo minuto, a primeira chamada já pode ser recusada (a janela é de 1 minuto). Gasto e limites de uma chave: `curl -s "localhost:4000/key/info?key=$HELPDESK_GATEWAY_KEY" -H "Authorization: Bearer $LITELLM_MASTER_KEY" | jq '.info | {spend, max_budget, rpm_limit}'`.

## Mapa de decisões

| ADR | nível | resumo |
|---|---|---|
| [0001](docs/adr/0001-usar-ai-gateway-self-hosted.md) | solução | LiteLLM Proxy self-hosted entre a app e os providers; chaves e modelos físicos só no gateway |
| [0002](docs/adr/0002-capacidades-logicas.md) | solução | uma capacidade lógica por feature, com primário, fallback técnico e (se aceito) modelo fraco |
| [0003](docs/adr/0003-modo-de-execucao-por-feature.md) | solução | F1 e F4 síncronas com timeout, F2 streaming SSE, F3 Asynchronous Request-Reply |
| [0004](docs/adr/0004-politica-de-fallback.md) | solução | timeout, retry (3 por destino) e fallback no gateway; mini aceito em F1, F2, F3 e recusado na F4 |
| [0005](docs/adr/0005-governanca-de-chaves.md) | solução | chaves virtuais declarativas com orçamento e limite de requisições, criadas sem passo manual |
| [0006](docs/adr/0006-leitura-da-metrica.md) | software | leitura da Main Sequence; `schemas` declarado estável por natureza |
| [0007](docs/adr/0007-providers-aceitos-e-teto-de-gasto.md) | corporativa | OpenAI e Anthropic como providers aceitos, acesso só via gateway, teto de US$ 100/mês no helpdesk |
| [0008](docs/adr/0008-portas-e-adaptadores.md) | software | features dependem de portas; um único adaptador chama o gateway, montado só no `main` |
| [0009](docs/adr/0009-banco-do-gateway.md) | solução | serviço `gateway-db` (PostgreSQL) para chaves virtuais, orçamento e gasto |
| [0010](docs/adr/0010-tarefas-do-relatorio-em-processo.md) | software | tarefas da F3 em `asyncio` no próprio processo, estado em memória; sem fila nem worker |

## Diagnóstico da v1

Todas as medições foram feitas pela borda (`localhost:8000`), com o compose recebido no ar e `POST localhost:8090/admin/reset` antes de cada cenário. `P=localhost:8090` e `B='{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'`.

### Dor 1. O relatório do mês não chega (e continua sendo pago)

```bash
curl -s -o /dev/null -w 'status=%{http_code} total=%{time_total}s\n' -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
curl -s "$P/admin/calls?last=5000" | jq '[.[]|select(.task=="topics")]|length'   # repetir pelos minutos seguintes
```

Observado:

- `status=504 total=30.02s`: a borda (`edge/nginx.conf`, `proxy_read_timeout 30s`) desiste porque a aplicação passou 30 s sem enviar nenhum byte.
- No momento do 504 havia 4 chamadas `topics` em `/admin/calls`; 1 minuto depois, 10; a aplicação só parou depois de **34 chamadas em 5 min 23 s** (15:15:13 → 15:20:36), todas `200` no `claude-fake-large`, cada uma com ~6.700 tokens de entrada e ~9,8 s de duração.
- Total consumido por um pedido que ninguém recebeu: 222.114 tokens de entrada + 12.162 de saída ≈ **US$ 0,85** (preços do `claude-fake-large`). Quem paga é a empresa; o painel já recebeu 504. Desistir não é cancelar: o cliente HTTP (borda) foi embora, mas a thread do FastAPI seguiu até o fim.

Causa no código:

- `app/helpdesk/report.py:15-21`: o loop `for first in range(0, len(selected), config.TICKETS_PER_CALL)` chama o modelo **sequencialmente**, 34 lotes × ~9,8 s ≈ 333 s, dentro da requisição HTTP.
- `app/helpdesk/main.py:33-35`: a rota é síncrona e só responde no fim, sem nenhum byte antes; não há modo assíncrono nem cancelamento.
- `app/helpdesk/config.py:18`: `TICKETS_PER_CALL = 150` (necessário: 150 tickets ≈ 6.700 tokens, perto do contexto de 8.000).

### Dor 2. A sugestão deixa o atendente olhando uma tela parada

```bash
curl -sN -o /dev/null -w 'status=%{http_code} ttfb=%{time_starttransfer}s total=%{time_total}s ctype=%{content_type}\n' \
  -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' -d "$B"
```

Observado: `status=200 ttfb=15.97s total=15.97s ctype=application/json`. O primeiro byte chega junto com o último: 2.424 caracteres (606 tokens a 40 tokens/s + 0,8 s até o primeiro token). Em `/admin/calls`: `claude-fake-large`, `stream=false`, `duration_ms=15953`.

Causa no código:

- `app/helpdesk/llm.py:21-27` (`call_anthropic`): `messages.create(...)` sem `stream=True`; o texto só existe quando o provider termina.
- `app/helpdesk/suggestion.py:6` e `app/helpdesk/main.py:22-24`: a rota devolve um JSON (`ReplySuggestion`) montado no fim.

### Dor 3. Provider fora do ar ou travado para parte (ou todo) o helpdesk

**3a. Anthropic em `error_500`:**

```bash
curl -s -X POST $P/admin/failures -H 'Content-Type: application/json' -d '{"provider":"anthropic","mode":"error_500"}'
for r in tickets/classification tickets/reply-suggestion tickets/extraction; do
  curl -s -o /dev/null -w "$r status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/$r -H 'Content-Type: application/json' -d "$B"; done
curl -s -o /dev/null -w 'topics status=%{http_code}\n' -X POST localhost:8000/reports/topics -H 'Content-Type: application/json' -d '{"start":"2026-08-01","end":"2026-08-01"}'
curl -s "$P/admin/calls?last=20" | jq -c '.[]|[.provider,.model,.task,.status]'
```

Observado: F1 `200` e F4 `200` (OpenAI); **F2 `500` e F3 `500`**. `/admin/calls` mostra **3 chamadas `500`** ao `claude-fake-large` por requisição (a original + 2 retries padrão do SDK `anthropic`) e nenhuma tentativa em outro provider, embora o `gpt-fake-large` seja equivalente e estivesse saudável.

**3b. OpenAI em `timeout` (provider travado):**

```bash
curl -s -X POST $P/admin/failures -H 'Content-Type: application/json' -d '{"provider":"openai","mode":"timeout"}'
curl -s -o /dev/null -w 'F1 status=%{http_code} total=%{time_total}s\n' -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' -d "$B"
for i in $(seq 1 45); do curl -s -o /dev/null -m 40 -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' -d "$B" & done; sleep 3
curl -s -m 25 -o /dev/null -w 'health status=%{http_code} total=%{time_total}s\n' localhost:8000/health
curl -s -m 25 -o /dev/null -w 'F2 status=%{http_code} total=%{time_total}s\n' -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' -d "$B"
```

Observado: F1 `504` da borda em 30,01 s. Com 45 F1 concorrentes, `/admin/calls` registra **40 chamadas `openai` pendentes** (`duration_ms=null`) e, em seguida, **`/health` e a F2 (que usa a Anthropic, saudável) ficam sem resposta** (`status=000` após 25 s). O provider travado esgotou o threadpool do FastAPI (40 threads do anyio): o helpdesk inteiro parou, não só a feature afetada. Cada thread fica presa até 300 s (o `timeout` do provider) × 3 tentativas.

Causa no código:

- `app/helpdesk/llm.py:8-9`: `OpenAI(...)` e `Anthropic(...)` sem `timeout` nem `max_retries`: valem os padrões dos SDKs, **600 s de timeout e 2 retries** (até ~30 min por chamada), contra 30 s da borda.
- `app/helpdesk/classification.py:11`, `extraction.py:12`, `suggestion.py:6`, `report.py:19`: cada feature chama diretamente **uma** função de **um** provider (`call_openai` / `call_anthropic`); não existe destino alternativo.
- `app/helpdesk/main.py`: rotas `def` síncronas, todas no mesmo threadpool, inclusive `/health`.

### Dor 4. Trocar o modelo de uma feature exige mudar código e reconstruir

```bash
sed -i '' 's/CLASSIFICATION_MODEL = "gpt-fake-large"/CLASSIFICATION_MODEL = "gpt-fake-mini"/' app/helpdesk/config.py
docker compose up -d --build --wait app
curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' -d '{"ticket_id":"TK-1","text":"Fui cobrado duas vezes"}'
curl -s "$P/admin/calls?last=1" | jq -c '.[]|[.provider,.model,.task]'
git checkout app/helpdesk/config.py && docker compose up -d --build --wait app   # desfeito
```

Observado: a troca só aparece em `/admin/calls` (`["openai","gpt-fake-mini","classify"]`) depois de **editar código, reconstruir a imagem e reiniciar o container `app`** (o `docker compose ps` mostra `Up 2 seconds`). Trocar de *provider* é pior: além do nome, muda a função chamada (`call_openai` → `call_anthropic`) dentro da feature.

Causa no código:

- `app/helpdesk/config.py:9-13`: nomes de modelos físicos (`gpt-fake-large`, `claude-fake-large`) como constantes no código.
- `app/helpdesk/config.py:3-4`: chaves dos providers lidas pela aplicação (`FAKE_OPENAI_KEY`, `FAKE_ANTHROPIC_KEY`), que chegam por `env_file: .env` em `compose.yaml`.
- `app/helpdesk/classification.py:11` (e equivalentes): a feature escolhe o provider pelo nome da função.

### Reconhecimento: large × mini, direto no provider

As 4 tarefas chamadas nos 4 modelos com o mesmo ticket (`"Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065. Meu fone de ouvido bluetooth chegou assim."`):

| Tarefa | large (gpt e claude) | mini (gpt e claude) |
|---|---|---|
| classify | `{"category":"product_defect","priority":"medium"}`, ~1,13 s | **idêntico**, ~0,39 s |
| extract | `{"order_number":"#605065","product":"fone de ouvido bluetooth"}` | **`{"order_number":"#530720","product":null}`**: pegou a nota fiscal e perdeu o produto |
| suggest | 2.451 caracteres, 613 tokens, ~16,1 s | 1.101 caracteres, 276 tokens, ~2,1 s: mesma abertura e passos, texto mais curto |
| topics (150 tickets) | 15 temas, 361 tokens de saída, ~9,8 s | **idêntico**, ~2,7 s |
