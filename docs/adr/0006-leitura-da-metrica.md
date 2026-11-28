# 0006. Ler a métrica de acoplamento com uma exceção declarada: `schemas` é estável por natureza

- Status: aceita
- Data: 2026-11-28
- Nível: software

## Contexto

O script `metrics/coupling.py` aplica a régua fixa do desafio (componente = módulo `.py` de `app/helpdesk/`, exceto `__init__.py`; Ca/Ce por imports internos; A = classes que herdam de `Protocol`/`ABC` ÷ classes; D = |A + I − 1|). Zona de dor: A < 0,5 **e** I < 0,5 **e** D ≥ 0,5.

| versão | componentes na zona de dor |
|---|---|
| v1-coupled | `config` (D 1,00), `llm` (D 0,80), `schemas` (D 1,00) |
| v2-decoupled | `schemas` (D 1,00) |
| main | `schemas` (D 1,00) |

## Opções consideradas

1. Tornar `schemas` "abstrato" (ex.: Protocols para DTOs) ou criar imports artificiais para mexer em I: seria desenhar o código em função da fórmula.
2. **Declarar `schemas` como estável por natureza**, com justificativa, e não abrir outras exceções.

## Decisão

Opção 2. `schemas` contém só **tipos de valor** do contrato do helpdesk: os modelos pydantic de entrada e saída das quatro rotas (que o enunciado fixa: "as quatro features são fixas no que recebem e no resultado que produzem"), o estado de uma tarefa de relatório e dois erros de domínio (`InvalidModelOutput`, `InvalidPeriod`). Não tem lógica, I/O nem dependência interna (Ce = 0). Ser muito usado (Ca = 7) e concreto é o esperado para um vocabulário compartilhado; ele muda quando o contrato HTTP muda, não quando muda provider, modelo ou modo de execução, que eram as fontes de mudança da v1.

**Não são exceção** (e não estão na zona): o componente que chama o gateway (`adapters.gateway`: I 0,50, D 0,50) e os de feature (`classification`, `suggestion`, `report`, `extraction`: I 0,67, D 0,33).

Leitura dos demais pontos:

- `ports` (A 0,75, I 0,11, D 0,14): abstrato e estável, perto da Main Sequence: é para onde as dependências apontam.
- adaptadores (`adapters.gateway`, `adapters.tickets_file`: I 0,50; `adapters.memory_jobs`: I 0,67): concretos, dependem só de `ports` (e `schemas`) e só são conhecidos pelo `main`.
- `main` (I 1,00, D 0): ponto de composição, instável por definição.
- O D das features subiu de 0,25 (v1) para 0,33: elas ficaram menos instáveis porque deixaram de importar concretos (`llm`, `config`). A métrica aponta onde olhar; o critério de pronto é estrutural (ver `docs/refactoring-plan.md`).

## Consequências

- Se `schemas` passar a ter lógica ou I/O, a exceção deixa de valer e precisa ser revista.
- Qualquer outro componente que caia na zona de dor é defeito, não exceção.

## Evidência

```bash
python3 metrics/coupling.py app/helpdesk main          # coluna "zona de dor": só schemas
cat metrics/results/main.csv
```
