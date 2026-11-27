"""Smoke test E2E de actualización incremental de perfil con review.persisted (F4)."""

from __future__ import annotations

import json
import sys
import time
import urllib.request
import uuid

GATEWAY_BASE = "http://localhost:8080/api"


def _get_json(url: str) -> dict | list:
    with urllib.request.urlopen(url, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(url: str, payload: dict) -> int:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status


def main() -> int:
    print("=== Smoke Test: Perfil Incremental tras review.persisted (F4) ===")
    status_body = _get_json(f"{GATEWAY_BASE}/status")
    if not isinstance(status_body, dict) or status_body.get("phase") != "ready":
        print(f"[FAIL] El sistema debe estar en 'ready' (actual={status_body}).")
        return 1

    user_id = "usr_0001"
    recs_before = _get_json(f"{GATEWAY_BASE}/users/{user_id}/recommendations")
    assert isinstance(recs_before, list) and len(recs_before) > 0
    target_movie = recs_before[0]
    target_id = target_movie["movie"]["id"]
    target_title = target_movie["movie"].get("title")
    print(f"Película top-1 inicial para {user_id}: {target_id} ({target_title})")

    iid = str(uuid.uuid4())
    code = _post_json(
        f"{GATEWAY_BASE}/interactions",
        {
            "interaction_id": iid,
            "user_id": user_id,
            "movie_id": target_id,
            "rating": 5,
            "comment": "Excelente película verificada en prueba incremental.",
        },
    )
    if code != 202:
        print(f"[FAIL] POST /api/interactions devolvió HTTP {code} (esperado 202).")
        return 1

    deadline = time.monotonic() + 15.0
    updated = False
    while time.monotonic() < deadline:
        recs_after = _get_json(f"{GATEWAY_BASE}/users/{user_id}/recommendations")
        if isinstance(recs_after, list):
            after_ids = [r["movie"]["id"] for r in recs_after]
            if target_id not in after_ids:
                updated = True
                break
        time.sleep(0.5)

    if not updated:
        print(f"[FAIL] {target_id} sigue en recomendaciones tras 15s (no se reflejó la reseña).")
        return 1

    print(
        f"[PASS] Reseña persistida reflejada sin reentrenamiento global: "
        f"{target_id} salió de las recomendaciones no vistas de {user_id}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
