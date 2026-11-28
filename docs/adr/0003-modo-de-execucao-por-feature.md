# 0003. Decidir o modo de execução feature por feature: síncrono (F1, F4), streaming (F2), assíncrono (F3)

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

Na v1 as quatro rotas eram síncronas. A borda (`edge/nginx.conf`) encerra com 504 quando a aplicação passa **30 s sem enviar nenhum byte** (`proxy_read_timeout 30s`), e quando desiste a aplicação continua trabalhando (Diagnóstico, dor 1: 34 chamadas e US$ 0,85 depois do 504). Medidas no provider simulado: classificação ~1,1 s, extração ~1,1 s, sugestão ~16 s (2.400 caracteres a 40 tokens/s, 0,8 s até o primeiro token), relatório do mês 34 lotes × ~9,8 s ≈ 333 s sequencial.

Perguntas da árvore de decisão, em ordem: **alguém está esperando agora?** → **cabe no orçamento de latência?** → **é consumível aos poucos?**

## Opções consideradas

Para cada feature: síncrono (resposta inteira no corpo), streaming (SSE, `text/event-stream`), Asynchronous Request-Reply (202 + `Location` + polling + 303).

## Decisão

### F1 Classificar ticket: síncrono

- Alguém espera? **Sim**: o cliente espera a confirmação na tela, na abertura do ticket.
- Cabe no orçamento? **Sim**: ~1,1 s, requisito ≤ 3 s; saída curta de valores fixos.
- Consumível aos poucos? **Não**: `{"category","priority"}` só tem valor completo.
- Timeout explícito: 4 s por tentativa no gateway (1 tentativa em timeout, até 3 em erro 5xx/429), 3 destinos ⇒ pior caso 12 s; a feature desiste em 14 s (`TIMEOUT_S` em `classification.py`) com **503** explícito. Nunca chega aos 30 s da borda.

### F2 Sugerir resposta: streaming (SSE)

- Alguém espera? **Sim**: o atendente está olhando a tela.
- Cabe no orçamento? **Não como resposta inteira**: ~16 s parados (dor 2). Abaixo dos 30 s da borda, mas o requisito é primeiro trecho em ≤ 1,5 s.
- Consumível aos poucos? **Sim**: o atendente começa a ler e editar assim que o texto aparece; saída longa.
- Contrato: `200 text/event-stream`, eventos `data: {"chunk": ...}`, fim com `event: end` / `data: {"ticket_id"}`; falha no meio vira `event: error` / `data: {"ticket_id","message":"A geração foi interrompida"}` (o status já foi enviado). Se **nenhum** destino responder antes do primeiro trecho, a rota devolve **503** JSON (o 200 só sai com texto na mão).
- O streaming também resolve a borda: com bytes fluindo, o `proxy_read_timeout` nunca dispara. A `app` envia `X-Accel-Buffering: no` para o nginx não acumular a resposta (a borda não pode ser alterada e não desliga `proxy_buffering`).
- Assíncrono foi descartado: liberaria a conexão, mas o atendente quer ler enquanto gera; polling de texto parcial reinventaria o streaming com mais peças.

### F3 Relatório de temas: Asynchronous Request-Reply

- Alguém espera? **Não**: painel interno no navegador, "ninguém fica esperando olhando para ele".
- Cabe no orçamento? **Não**: mesmo com 8 lotes em paralelo, o mês leva ~50-56 s (medido), acima dos 30 s da borda; sequencial, ~5,5 min.
- Consumível aos poucos? **Não**: o relatório só faz sentido somado (contagens e exemplos agregados por tema).
- Streaming foi descartado: manteria a conexão aberta por quase um minuto sem nada útil para mostrar. Callback/webhook: o painel não expõe callback.
- Contrato: `POST` → **202** com `Location: /reports/topics/status/{id}` e `Retry-After: 5`; `GET status` → **200** `{"state": "pending"|"running", "progress": "1800/5000"}` ou `{"state": "failed", "reason": ...}`; quando `done` → **303** `Location: /reports/topics/{id}`; `GET /reports/topics/{id}` → **200** com o relatório (409 se ainda não pronto, 404 se o id não existe). Validação de período continua síncrona (422).
- Execução: tarefa `asyncio` no próprio processo (ADR 0010), lotes de 150 tickets com até 8 em paralelo, **fail-fast**: o primeiro lote que falha (depois de toda a cadeia de fallback do gateway) cancela os demais e marca `failed` com o motivo. Pior caso por lote: 3 destinos × 15 s = 45 s + backoff, abaixo dos 60 s exigidos; qualquer exceção leva a `failed`, nunca fica preso em `running`.
- Resultado idêntico ao sequencial: os lotes são somados na ordem original.

### F4 Extrair dados do pedido: síncrono

- Alguém espera? **Sim, uma máquina**: a automação de troca e devolução consome o resultado na hora, sem revisão humana.
- Cabe no orçamento? **Sim**: ~1,1 s.
- Consumível aos poucos? **Não**: dois campos que só valem juntos e validados (`#` + 6 dígitos).
- Timeout explícito: 4 s por tentativa, 2 destinos (sem modelo fraco, ADR 0004) ⇒ pior caso 8 s; a feature desiste em 14 s com **503**. Um erro explícito é o sinal certo para a automação mandar o ticket para tratamento manual.

## Consequências

- F2 e F3 mudaram de contrato depois da tag `v2-decoupled` (evolução deliberada). A suíte de caracterização na `main` foi atualizada: F2 compara a concatenação dos trechos com o mesmo texto fixado na v1; F3 compara o relatório obtido após o 303 com o mesmo JSON fixado na v1.
- F3 passa a ter estado (tarefas em memória). Reinício da `app` perde tarefas em andamento (fora de escopo, ADR 0010).
- Rotas passaram a `async def` com o SDK assíncrono: um provider travado não esgota mais o threadpool (dor 3b), e `/health` não depende das chamadas de IA.

## Evidência

Suíte `tests/acceptance` (`./tests/run.sh tests/acceptance`), medida pela borda:

- `test_f1_completes_within_3s` (~1,1 s);
- `test_f2_first_chunk_within_1_5s_and_before_half_of_total` (primeiro trecho em ~0,82 s; total ~18 s);
- `test_f3_month_accepted_within_1s_and_report_available_later` (202 em ~45 ms; 303 em ~56 s; `total_tickets` 5000; 34 chamadas `topics` em `/admin/calls`);
- `test_f3_with_both_providers_down_fails_with_reason_within_60s` (`failed` em ~13 s);
- `test_f1_with_primary_in_timeout_answers_within_15s` (~5,1 s via fallback) e `test_f1_with_everything_in_timeout_fails_explicitly_within_15s` (503 em ~12,1 s);
- `test_f2_midstream_error_reaches_client_as_error_event`.
