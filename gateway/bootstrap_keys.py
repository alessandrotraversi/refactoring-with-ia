"""Cria (ou atualiza) as chaves virtuais declaradas em /gateway/keys.yaml, sem passo manual.

Idempotente: roda a cada start do gateway. Chave inexistente -> /key/generate com o valor fixo;
chave existente -> /key/update com os limites do arquivo (o arquivo é a fonte da verdade).
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

import yaml

BASE = "http://127.0.0.1:4000"
MASTER = os.environ["LITELLM_MASTER_KEY"]


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BASE}{path}", data=data, method=method, headers={
        "Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"{}")


def resolve(value):
    if isinstance(value, str) and value.startswith("os.environ/"):
        return os.environ[value.split("/", 1)[1]]
    return value


def wait_ready(deadline: float) -> None:
    while time.time() < deadline:
        try:
            if call("GET", "/health/readiness")[0] == 200:
                return
        except Exception:
            pass
        time.sleep(1)
    sys.exit("gateway não ficou pronto a tempo")


def main() -> None:
    wait_ready(time.time() + 300)
    with open("/gateway/keys.yaml", encoding="utf-8") as f:
        keys = yaml.safe_load(f)["keys"]
    for spec in keys:
        spec = {k: resolve(v) for k, v in spec.items()}
        status, _ = call("GET", f"/key/info?key={spec['key']}")
        if status == 200:
            status, body = call("POST", "/key/update", spec)
            action = "atualizada"
        else:
            status, body = call("POST", "/key/generate", spec)
            action = "criada"
        if status != 200:
            sys.exit(f"falha na chave {spec.get('key_alias')}: {status} {body}")
        print(f"[bootstrap] chave {spec.get('key_alias')} {action}", flush=True)
    open("/tmp/gateway-ready", "w").close()


if __name__ == "__main__":
    main()
