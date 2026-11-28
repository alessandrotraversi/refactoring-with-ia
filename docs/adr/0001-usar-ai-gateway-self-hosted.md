# 0001. Colocar um AI Gateway self-hosted (LiteLLM Proxy) entre a aplicação e os providers

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

Na v1 cada feature chamava o SDK de um provider (Diagnóstico, dores 3 e 4): o nome do modelo físico, a URL, o formato de API e a chave do provider moravam em `app/helpdesk/config.py` e `llm.py`. Consequências medidas:

- trocar um modelo exigiu editar código, reconstruir a imagem e reiniciar a `app` (dor 4);
- com a Anthropic em `error_500`, F2 e F3 caíram (3 tentativas no mesmo provider, nenhuma no `gpt-fake-large` equivalente e saudável) (dor 3a);
- `llm` e `config` estavam na zona de dor (D = 0,80 e 1,00): concretos, estáveis por posição e justamente o que mais muda.

Restrições: o avaliador sobe tudo localmente (gateway SaaS não serve); chaves dos providers não podem chegar à `app`; precisamos de chaves virtuais, orçamento, limite de requisições, retry, fallback e troca de modelo sem tocar na `app`.

## Opções consideradas

1. **Biblioteca na aplicação** (ex.: SDK do LiteLLM importado pela `app`): resolve formato e fallback, mas as chaves dos providers continuam no ambiente da `app` e trocar modelo continua exigindo reiniciar a `app`.
2. **Proxy HTTP genérico** (nginx/Envoy) na frente dos providers: não entende formatos de API, tokens, custo nem chaves virtuais.
3. **AI Gateway self-hosted: LiteLLM Proxy** (`ghcr.io/berriai/litellm:v1.102.1`, a versão testada pelo provider-fake), como serviço `gateway` no compose, com configuração versionada em `gateway/`.

## Decisão

Opção 3. A `app` fala **só** com o gateway, pela API compatível com OpenAI (`POST /v1/chat/completions`), com uma chave virtual própria (`HELPDESK_GATEWAY_KEY`) e nomes lógicos (ADR 0002). O gateway é o único lugar com `FAKE_OPENAI_KEY` / `FAKE_ANTHROPIC_KEY`, preços, timeouts por destino, retries e fallbacks (ADR 0004), e chaves com orçamento/limite (ADR 0005).

Posição: `edge (nginx) → app → gateway → provider-fake`. O gateway não fica exposto para fora da rede do compose na produção; a porta `4000` é publicada no host apenas para o roteiro de governança do README.

## Consequências

- Trocar modelo ou provider de uma capacidade = editar `gateway/config.yaml` e `docker compose restart gateway` (13 s até ficar saudável); a `app` não é reconstruída nem reiniciada.
- A `app` perde a dependência do SDK `anthropic`; só usa o SDK `openai` como cliente HTTP do gateway, num único componente (ADR 0008).
- Passa a existir uma peça a operar (o gateway) e um banco para ele (ADR 0009). O gateway vira ponto único de falha: se cair, todas as features de IA respondem 503 (rápido, sem 504).
- Retries configurados em dois lugares se multiplicam: o SDK da `app` roda com `max_retries=0` e o LiteLLM com `litellm_settings.max_retries: 0` para o cliente interno; o retry é só do router (ADR 0004).
- Limitação encontrada: o LiteLLM não conhece o preço dos modelos simulados; os preços foram declarados por deployment (`input_cost_per_token`/`output_cost_per_token`) em `gateway/config.yaml`.

## Evidência

```bash
grep -rE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY|sk-fake-openai|sk-ant-fake" app/   # vazio
docker compose exec app env | grep -E "FAKE|sk-"                                                      # só GATEWAY_API_KEY
docker compose config | sed -n '/^  app:/,/^  [a-z]/p'                                               # sem env_file nem chaves de provider
```

Roteiro de troca de modelo no README: a chamada seguinte aparece em `/admin/calls` com o novo modelo e o `StartedAt` do container `app` não muda.
