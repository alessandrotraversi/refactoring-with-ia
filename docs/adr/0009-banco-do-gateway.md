# 0009. Adicionar o serviço `gateway-db` (PostgreSQL) para as chaves virtuais do gateway

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

Requisito 5 (governança mínima): "pelo menos uma chave com orçamento (budget) e uma com limite de requisições", e a aplicação usa "uma chave do próprio gateway (virtual key ou equivalente)". No LiteLLM Proxy, chaves virtuais, orçamento e gasto por chave exigem banco de dados; só com a `master_key` não há chaves virtuais.

## Opções consideradas

1. Usar só a `master_key` na aplicação: não atende orçamento/limite por chave e dá à aplicação a chave de administração.
2. Implementar orçamento e limite na aplicação: duplica o que o gateway já faz e espalha governança.
3. **PostgreSQL dedicado ao gateway** (`postgres:16-alpine`, serviço `gateway-db`), sem porta publicada.

## Decisão

Opção 3. O serviço `gateway-db` existe **só** para o gateway (chaves, orçamentos, gasto); nenhum outro serviço o acessa. As chaves são criadas sem passo manual pelo bootstrap do gateway (ADR 0005).

## Consequências

- Mais um container a operar; o gateway leva ~15-50 s para subir (migrações do Prisma na primeira vez).
- Os dados ficam no volume anônimo do container: sobrevivem a `restart`, somem com `docker compose down -v`. Para o desafio é suficiente; em produção seria um banco gerenciado com backup.

## Evidência

`docker compose ps gateway-db` saudável; `curl -s "localhost:4000/key/info?key=sk-demo-rpm-0001" -H "Authorization: Bearer sk-gateway-master-0001"` devolve a chave com `rpm_limit: 2`.
