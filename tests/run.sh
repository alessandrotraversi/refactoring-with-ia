#!/usr/bin/env sh
# Roda uma suíte de testes contra o ambiente do compose já no ar (docker compose up -d --wait).
# Uso: ./tests/run.sh [caminho-da-suíte]   (padrão: tests/characterization)
# Roda dentro de um container python:3.12 para não depender do Python da máquina;
# o container alcança a borda (localhost:8000) e o provider (localhost:8090) pelo host.
set -e
SUITE="${1:-tests/characterization}"
cd "$(dirname "$0")/.."
exec docker run --rm --add-host=host.docker.internal:host-gateway \
  -e BASE_URL=http://host.docker.internal:8000 \
  -e PROVIDER_URL=http://host.docker.internal:8090 \
  -e GATEWAY_URL=http://host.docker.internal:4000 \
  -v "$PWD":/w -w /w python:3.12-slim \
  sh -c "pip install -q --disable-pip-version-check --root-user-action=ignore -r tests/requirements.txt && python -m pytest -q -p no:cacheprovider $SUITE"
