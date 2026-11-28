# 0002. Pedir capacidades lógicas, não modelos: uma capacidade por feature, com destinos ordenados

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

Com o gateway (ADR 0001), a aplicação precisa nomear o que pede. Se pedir `gpt-fake-large`, o acoplamento só mudou de lugar. As quatro features têm necessidades diferentes de latência, qualidade e fallback (ADR 0003 e 0004), então um nome genérico como `large` não permitiria políticas por feature.

## Opções consideradas

1. Nomes por tamanho (`smart`, `fast`), compartilhados entre features.
2. **Um nome lógico por feature** (`helpdesk-classify`, `helpdesk-suggest`, `helpdesk-topics`, `helpdesk-extract`), cada um com sua própria cadeia de destinos.
3. Um nome lógico por tarefa do provider, com política na aplicação.

## Decisão

Opção 2. A aplicação conhece só os quatro nomes; cada feature declara o seu (`CAPABILITY` em `classification.py`, `suggestion.py`, `report.py`, `extraction.py`). Atrás de cada nome, o gateway mantém até três grupos (`gateway/config.yaml`):

| capacidade lógica | feature | primário | fallback técnico (`-backup`) | modelo fraco (`-weak`) | timeout por tentativa |
|---|---|---|---|---|---|
| `helpdesk-classify` | F1 | `gpt-fake-large` | `claude-fake-large` | `gpt-fake-mini` | 4 s |
| `helpdesk-suggest` | F2 | `claude-fake-large` | `gpt-fake-large` | `gpt-fake-mini` | 5 s sem bytes (stream) |
| `helpdesk-topics` | F3 | `claude-fake-large` | `gpt-fake-large` | `gpt-fake-mini` | 15 s |
| `helpdesk-extract` | F4 | `gpt-fake-large` | `claude-fake-large` | **nenhum** (ADR 0004) | 4 s |

O primário de cada capacidade é o mesmo modelo da v1, para que a v2 mantivesse as saídas fixadas pela caracterização. O fraco é o `gpt-fake-mini` em todas as capacidades em que é aceito: é o mais barato (US$ 0,15 / 0,60 por 1M) e, para as tarefas em que o mini é aceito, `gpt-fake-mini` e `claude-fake-mini` dão a mesma saída.

A chave da aplicação só tem acesso aos quatro nomes sem sufixo; os grupos `-backup`/`-weak` são alcançados apenas pela política de fallback do gateway.

## Consequências

- Mudar a política de uma feature (ex.: aceitar ou recusar modelo fraco) não afeta as outras.
- O nome lógico vira contrato entre a feature e a infraestrutura: renomear exige mudar os dois lados.
- Mais entradas no `model_list` (11); âncoras YAML (`x-gpt-large`, ...) evitam repetir URL, chave e preço.

## Evidência

`grep -rn "CAPABILITY =" app/helpdesk/` lista os quatro nomes. Uma chamada da chave da aplicação a um nome físico é recusada pelo gateway sem chegar ao provider (`tests/acceptance/test_governance.py::test_app_key_only_sees_logical_capabilities`).
