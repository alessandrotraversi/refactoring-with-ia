#!/bin/sh
# Sobe o LiteLLM Proxy e, em paralelo, garante as chaves virtuais declaradas em keys.yaml.
# O healthcheck do serviço só fica verde quando as chaves existem (/tmp/gateway-ready),
# então quem depende do gateway (app) nunca o encontra sem a própria chave.
set -e
rm -f /tmp/gateway-ready
/app/.venv/bin/python /gateway/bootstrap_keys.py &
exec litellm --config /gateway/config.yaml --port 4000 --num_workers 1
