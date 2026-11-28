# Plano de refatoração: do acoplamento ao gateway

Ponto de partida medido: [`metrics/results/v1-coupled.csv`](../metrics/results/v1-coupled.csv) ([gráfico](../metrics/results/v1-coupled.svg)), com o script [`metrics/coupling.py`](../metrics/coupling.py) e a régua do requisito 3.

| componente | Ca | Ce | I | A | D | leitura |
|---|---|---|---|---|---|---|
| config | 6 | 0 | 0,00 | 0,00 | **1,00** | zona de dor: concreto, todo mundo depende dele, e é justamente o que muda (modelo, chave, URL) |
| llm | 4 | 1 | 0,20 | 0,00 | **0,80** | zona de dor: concreto, 4 features dependem do SDK de cada provider através dele |
| schemas | 5 | 0 | 0,00 | 0,00 | **1,00** | zona de dor pela fórmula, mas são tipos de valor do contrato HTTP (ver ADR da métrica) |
| tickets | 1 | 1 | 0,50 | 0,00 | 0,50 | lê arquivo via `config`; feature de relatório depende do concreto |
| classification, extraction, suggestion | 1 | 3 | 0,75 | 0,00 | 0,25 | dependem de `llm` + `config` concretos |
| report | 1 | 4 | 0,80 | 0,00 | 0,20 | idem, mais `tickets` |
| main | 0 | 5 | 1,00 | 0,00 | 0,00 | ponto de composição: instável por definição, OK |

## Componentes-alvo e estratégia (versão original)

| alvo | problema | estratégia |
|---|---|---|
| `llm` | componente concreto e estável (I = 0,2) que carrega o que mais muda: SDKs, provider, modelo, formato | **Inverter a dependência**: criar uma porta abstrata `ports.LLMGateway` (Protocol, A = 1) da qual as features dependem; a implementação concreta vira um adaptador (`adapters.gateway`) que só o ponto de composição conhece e que fala com o AI Gateway por nomes lógicos. `llm` deixa de existir. |
| `config` | 6 dependentes de um módulo com chaves e nomes de modelos físicos | **Reduzir Ca**: tirar as chaves e os modelos físicos (vão para o gateway); o que sobra (URL e chave do gateway) é lido num único lugar. Plano original: manter `config` só com `GATEWAY_URL`, `GATEWAY_KEY` e os nomes lógicos, importado pelo adaptador e pelas features. |
| `tickets` | feature `report` depende do arquivo concreto | **Inverter a dependência**: porta `ports.TicketSource`; implementação `adapters.tickets_file` recebe o caminho no construtor. |
| features (`classification`, `suggestion`, `extraction`, `report`) | importam `llm` e `config` concretos e `fastapi.HTTPException` | **Compor em vez de acoplar**: cada feature vira uma classe que recebe a porta no construtor (injeção pelo `main`); erros de domínio no lugar de `HTTPException`, traduzidos para HTTP no `main` (mesmo status e mesmo `detail` da v1). |
| `schemas` | zona de dor pela fórmula | **Não mexer**: tipos de valor do contrato; declarar no ADR da métrica como estável por natureza. |

## Critério de pronto (baseado na métrica)

1. Nenhum componente na zona de dor (A < 0,5 **e** I < 0,5 **e** D ≥ 0,5), exceto os declarados no [ADR da métrica](adr/0006-leitura-da-metrica.md) como estáveis por natureza (só `schemas`). O componente que chama o gateway e os de feature não podem ser exceção.
2. O código que chama o gateway mora num único componente (`adapters.gateway`) e **nenhuma feature o importa** (Ca do adaptador = 1, só `main`).
3. Features com Ce apenas para abstrações (`ports`) e tipos de valor (`schemas`).
4. `grep -rE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/` vazio.
5. Suíte de caracterização passando **sem alteração** (`git diff v1-coupled -- tests/characterization/` vazio).

## Piloto: `classification` atrás da porta `LLMGateway`

Escopo do piloto: **um único componente de feature** (`classification`), mais o mínimo para ele existir: a porta `ports.LLMGateway` (Protocol) e o adaptador `adapters.gateway` (SDK `openai` apontado para o LiteLLM, capacidade lógica `helpdesk-classify`, chave virtual `helpdesk-app`). `suggestion`, `extraction` e `report` continuaram no `llm.py` legado; para o ambiente rodar durante o piloto, o serviço `app` recebeu temporariamente o `.env` por um override fora do repositório.

Medição antes (v1-coupled) e depois do piloto ([`metrics/results/pilot/pilot-after.csv`](../metrics/results/pilot/pilot-after.csv)):

| componente | antes (Ca, Ce, I, A, D) | depois (Ca, Ce, I, A, D) |
|---|---|---|
| classification | 1, 3, 0,75, 0, 0,25 | 1, **2**, 0,67, 0, 0,33 |
| llm | 4, 1, 0,20, 0, **0,80** | **3**, 1, 0,25, 0, 0,75 |
| config | 6, 0, 0, 0, **1,00** | **5**, 0, 0, 0, 1,00 |
| ports (novo) | – | 2, 0, 0, **1,00**, **0,00** |
| adapters.gateway (novo) | – | 1, 1, 0,50, 0, 0,50 |

Testes: suíte de caracterização **18/18** contra o piloto; `/admin/calls` mostrou `classify` ainda no `gpt-fake-large` (mesmo modelo, agora escolhido pelo gateway).

O que o piloto mostrou:

1. A inversão funciona como previsto: a porta nasce **na** Main Sequence (A = 1, I = 0, D = 0) e a feature perdeu as duas dependências concretas (`llm`, `config`).
2. O D da feature **subiu** (0,25 → 0,33): ela ficou menos instável e continua concreta. Ou seja, "baixar o D de cada componente" não é o critério certo para feature; o critério certo é o que ela importa (só abstração e tipos de valor). O critério de pronto já estava escrito assim (itens 1 a 3), e foi mantido.
3. Medi também a variante do plano original, em que o adaptador e a feature leem URL, chave e nome lógico de `config` ([`pilot-variant-a.csv`](../metrics/results/pilot/pilot-variant-a.csv)): `config` vai de Ca 6 para **Ca 7**, continua com D = 1,00 e vira o novo hub de que todos dependem. O plano original trocava um ponto de acoplamento por outro.

## Revisão do plano (depois do piloto)

| item | plano original | plano revisado | por quê |
|---|---|---|---|
| `config` | manter só com `GATEWAY_URL`, `GATEWAY_KEY` e nomes lógicos, importado por adaptador e features | **eliminar `config`**. O ambiente é lido só no ponto de composição (`main`) e injetado nos construtores (`GatewayClient(url, key)`, `JsonlTicketSource(path)`); cada feature declara a própria capacidade lógica (`CAPABILITY = "helpdesk-classify"`) | a variante A do piloto mostrou `config` crescendo para Ca 7 e D 1,00; o nome lógico é parte do contrato da feature com o gateway, não configuração global; URL e chave só interessam a quem monta o adaptador |
| parâmetros do relatório | `TICKETS_PER_CALL` em `config` | constante em `report` | só o relatório usa; é consequência do contexto de 8.000 tokens, não algo que se ajusta por ambiente |
| erros | não previsto | `InvalidModelOutput` e `InvalidPeriod` em `schemas` (tipos de valor do contrato), traduzidos para 502/422 em `main` com o mesmo `detail` da v1 | ao tirar `HTTPException` das features a suíte é quem garante que status e corpo continuam os mesmos |

## Escala e handoff para o agente de IA

Agente: **Claude Code** (modelo Claude Opus 5.5), no terminal, com acesso ao repositório e ao Docker.

O que foi entregue ao agente (o "contrato" do handoff):

- este plano, já revisado, com os componentes-alvo, a estratégia de cada um e o critério de pronto;
- a suíte de caracterização (`./tests/run.sh tests/characterization`) como juiz de comportamento, com a instrução explícita de **não alterar** `tests/characterization/`;
- o script de métrica (`python3 metrics/coupling.py app/helpdesk <nome>`) como juiz de estrutura;
- as restrições: não tocar em `provider-fake/`, `edge/`, `data/`; nenhum nome físico de modelo nem chave de provider em `app/`; manter um modelo `large` atrás de cada capacidade (um `mini` muda as saídas fixadas).

Como o resultado foi aceito ou rejeitado:

| passo | o que o agente produziu | verificação determinística | decisão |
|---|---|---|---|
| piloto, variante A | adaptador e feature lendo de `config` | métrica: `config` Ca 6 → 7, D 1,00 | **rejeitado** (ver Revisão) |
| piloto, variante B | URL e chave injetadas pelo `main` | métrica: `ports` D 0, `classification` só depende de `ports` e `schemas`; suíte 18/18 | aceito |
| escala | `suggestion`, `extraction`, `report` como classes com a porta injetada; `tickets` → `ports.TicketSource` + `adapters.tickets_file`; `llm.py`, `config.py` e o SDK `anthropic` removidos | suíte 18/18 sem alteração (`git diff v1-coupled -- tests/characterization/` vazio); `grep -rE "gpt-fake\|claude-fake\|FAKE_\|sk-fake\|sk-ant-fake" app/` vazio; `docker compose exec app env` sem chaves de provider; métrica abaixo | aceito |
| checagem do `/admin/calls` | – | depois da suíte: `classify` e `extract` no `gpt-fake-large`, `suggest` e `topics` no `claude-fake-large`, como na v1 | aceito |

O agente não avaliou o próprio trabalho: toda aceitação acima é um comando cuja saída não depende de opinião (testes, métrica, grep, `/admin/calls`).

## Resultado na v2-decoupled

[`metrics/results/v2-decoupled.csv`](../metrics/results/v2-decoupled.csv) ([gráfico](../metrics/results/v2-decoupled.svg)):

| componente | Ca | Ce | I | A | D |
|---|---|---|---|---|---|
| adapters.gateway | 1 | 1 | 0,50 | 0,00 | 0,50 |
| adapters.tickets_file | 1 | 1 | 0,50 | 0,00 | 0,50 |
| classification, extraction, report, suggestion | 1 | 2 | 0,67 | 0,00 | 0,33 |
| main | 0 | 7 | 1,00 | 0,00 | 0,00 |
| ports | 6 | 0 | 0,00 | 1,00 | 0,00 |
| schemas | 5 | 0 | 0,00 | 0,00 | 1,00 (estável por natureza, ADR 0006) |

Critério de pronto: itens 1 a 5 atendidos. `config` e `llm` saíram da zona de dor deixando de existir: o que eles carregavam (modelo físico, chave, provider, formato de API) foi para o gateway.

## Depois da tag: main

Os modos de execução (ADR 0003) acrescentaram uma porta (`ReportJobStore`), um erro da porta (`LLMUnavailable`) e um adaptador (`adapters.memory_jobs`). Medição ([`metrics/results/main.csv`](../metrics/results/main.csv), [gráfico](../metrics/results/main.svg)):

| componente | Ca | Ce | I | A | D |
|---|---|---|---|---|---|
| adapters.gateway | 1 | 1 | 0,50 | 0,00 | 0,50 |
| adapters.memory_jobs | 1 | 2 | 0,67 | 0,00 | 0,33 |
| adapters.tickets_file | 1 | 1 | 0,50 | 0,00 | 0,50 |
| classification, extraction, report, suggestion | 1 | 2 | 0,67 | 0,00 | 0,33 |
| main | 0 | 9 | 1,00 | 0,00 | 0,00 |
| ports | 8 | 1 | 0,11 | 0,75 | 0,14 |
| schemas | 7 | 0 | 0,00 | 0,00 | 1,00 (estável por natureza, ADR 0006) |

Critério de pronto mantido na `main`: só `schemas` na zona de dor; `adapters.gateway` com Ca 1 (só `main`); features dependendo só de `ports` e `schemas`. A suíte de caracterização foi atualizada para o contrato novo da F2 e da F3 (comparando com os mesmos golden files da v1) e passou a existir a suíte de aceite (`tests/acceptance`).
