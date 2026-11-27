"""Smoke test de warm start con artefactos persistidos del recomendador (F2)."""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

GATEWAY_BASE = "http://localhost:8080/api"


def _get_json(url: str) -> tuple[int, dict | list | None]:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, None
    except Exception:
        return 0, None


def main() -> int:
    print("=== Smoke Test: Warm Start con Artefactos Persistidos (F2) ===")
    subprocess.run(["docker", "compose", "down"], check=True)
    t0 = time.monotonic()
    subprocess.run(["docker", "compose", "up", "-d"], check=True)

    deadline = time.monotonic() + 120.0
    ready_at: float | None = None
    while time.monotonic() < deadline:
        code, body = _get_json(f"{GATEWAY_BASE}/status")
        if code == 200 and isinstance(body, dict) and body.get("phase") == "ready":
            ready_at = time.monotonic() - t0
            break
        time.sleep(0.5)

    if ready_at is None:
        print("[FAIL] El sistema no alcanzó 'ready' dentro de 120s.")
        return 1

    rec_code, rec_body = _get_json(f"{GATEWAY_BASE}/users/usr_0001/recommendations")
    if rec_code != 200 or not isinstance(rec_body, list) or len(rec_body) == 0:
        print(f"[FAIL] Recomendaciones devolvieron HTTP {rec_code} tras ready.")
        return 1

    logs_proc = subprocess.run(
        ["docker", "compose", "logs", "--tail=80", "recommender-service"],
        capture_output=True,
        text=True,
        check=True,
    )
    if "artefactos cargados desde disco sin reconstruir índices" not in logs_proc.stdout:
        print("[FAIL] No se detectó carga de artefactos desde disco en logs.")
        return 1

    print(
        f"[PASS] Warm start listo en {ready_at:.2f}s | "
        f"GET recommendations HTTP 200 ({len(rec_body)} ítems) | "
        "carga desde disco confirmada."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
