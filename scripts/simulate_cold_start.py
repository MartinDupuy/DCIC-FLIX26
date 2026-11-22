#!/usr/bin/env python3
"""scripts/simulate_cold_start.py.

Lanza una simulación controlada y pausada de la progresión del arranque en frío
(0% -> 10% -> 25% -> 40% -> 55% -> 70% -> 85% -> 100% -> ready)
para permitir la inspección visual en tiempo real del banner en el frontend (http://localhost:8080/).
"""

import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def post_json(url: str) -> tuple[int, dict | None]:
    req = Request(url=url, headers={"Accept": "application/json"}, data=b"", method="POST")
    try:
        with urlopen(req, timeout=5.0) as resp:
            data = resp.read().decode("utf-8")
            return resp.status, json.loads(data) if data else None
    except HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            parsed = body
        return e.code, parsed
    except URLError as e:
        print(f"[FAIL] Error conectando con {url}: {e.reason}")
        return 0, None


def get_status(base_url: str) -> dict | None:
    req = Request(url=f"{base_url}/status", headers={"Accept": "application/json"}, method="GET")
    try:
        with urlopen(req, timeout=3.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (HTTPError, URLError, OSError, json.JSONDecodeError):
        return None


def main() -> int:
    base_url = os.getenv("GATEWAY_URL", "http://localhost:8080/api").rstrip("/")
    step_delay = 3.0

    print("=" * 70)
    print("DCIC-Flix26: Demostración en Vivo del Banner de Arranque en Frío")
    print("Abre tu navegador en: http://localhost:8080/")
    print("=" * 70)

    url_sim = f"{base_url}/dev/simulate-cold-start?step_delay_seconds={step_delay}"
    print(f"[*] Solicitando simulación controlada con pausas de {step_delay}s por hito...")
    status_code, data = post_json(url_sim)

    if status_code != 200 or not isinstance(data, dict):
        print(f"[FAIL] Error iniciando simulación ({status_code}): {data}")
        return 1

    print(f"[OK] {data.get('message', 'Simulación iniciada')}\n")
    print("Monitoreando estado en vivo:")

    for _ in range(25):
        time.sleep(1.5)
        st = get_status(base_url)
        if st:
            phase = st.get("phase")
            prog = st.get("progress")
            detail = st.get("detail")
            print(f"  -> Fase: {phase:<8} | Progreso: {prog:>3}% | Detalle: {detail}")
            if phase == "ready" and prog == 100:
                print(
                    "\n[OK] Simulación completada. El banner se replegó suavemente en el frontend."
                )
                break

    return 0


if __name__ == "__main__":
    sys.exit(main())
