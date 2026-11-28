# 0010. Rodar as tarefas do relatório no próprio processo da aplicação, com estado em memória (sem fila nem worker)

- Status: aceita
- Data: 2026-11-28
- Nível: software

## Contexto

A F3 virou Asynchronous Request-Reply (ADR 0003): alguém precisa executar a tarefa depois do 202 e guardar o estado (`pending`, `running`, `done`, `failed`, progresso, motivo, resultado). O enunciado deixa fora de escopo "sobreviver a um reinício da aplicação com tarefas assíncronas em andamento" e "deduplicar pedidos repetidos", e exige um ADR para cada serviço novo no compose.

## Opções consideradas

1. Fila (Redis/RabbitMQ) + worker separado + banco de estado: sobrevive a reinício e escala horizontalmente; três peças novas a operar para um relatório pedido algumas vezes por mês.
2. **Tarefa `asyncio` no processo da aplicação** + estado em memória atrás da porta `ReportJobStore` (`adapters.memory_jobs`).

## Decisão

Opção 2. O trabalho é I/O-bound (espera do gateway), cabe no event loop da aplicação; o paralelismo dos lotes (8 por vez) é limitado por semáforo. O estado fica atrás de uma porta: trocar por Redis ou banco é um novo adaptador, sem mexer na feature.

## Consequências

- Nenhum serviço novo no compose.
- Reinício da `app` perde as tarefas em andamento e os relatórios prontos (o cliente recebe 404 no status e pode pedir de novo).
- Só funciona com **um** processo da aplicação (uvicorn com 1 worker, como hoje). Com várias réplicas, o status poderia cair numa réplica que não conhece a tarefa: aí a opção 1 passa a se justificar.
- Relatórios prontos ficam em memória até o reinício (sem expiração); o volume esperado é pequeno.

## Evidência

`app/helpdesk/adapters/memory_jobs.py`, `app/helpdesk/report.py` (`start`, `_run`, fail-fast com `TaskGroup`); `tests/acceptance/test_flows.py::test_f3_month_accepted_within_1s_and_report_available_later`.
