# Helpdesk com IA: da integração frágil à arquitetura resiliente

> Estado desta versão: **v2-decoupled**. Mesmo comportamento externo da v1 (mesmas rotas, todas síncronas), mas a aplicação chama os modelos só pelo AI Gateway (LiteLLM, serviço `gateway`), com nomes lógicos (`helpdesk-classify`, `helpdesk-suggest`, `helpdesk-topics`, `helpdesk-extract`) e a chave virtual `HELPDESK_GATEWAY_KEY`; as chaves dos providers vivem só no gateway. Plano e piloto em [`docs/refactoring-plan.md`](docs/refactoring-plan.md).
> O enunciado original está em [`docs/enunciado.md`](docs/enunciado.md).

## Como rodar

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
```

Testes de caracterização (rodam num container `python:3.12-slim`, contra a borda em `localhost:8000`; usam `/admin/reset` do provider-fake antes de começar):

```bash
./tests/run.sh tests/characterization
```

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
