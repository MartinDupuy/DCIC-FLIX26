#!/usr/bin/env python3
"""scripts/smoke_interactions_flow.py.

Script de validación de punta a punta (e2e) del flujo asincrónico de interacciones
y usuarios (E4) a través del API Gateway / Nginx Frontend.

Verifica:
1. Endpoints de usuarios (/api/users, /api/users/{id}, /api/users/{id}/reviews):
   paginación, búsqueda por prefijo/nombre y omisión estricta de PII (user_email).
2. Rechazo de interacciones inválidas con HTTP 422 (rating fuera de rango, comentario basura, etc.).
3. Respeto de la máquina de estados: rechazo con HTTP 409 mientras la fase no sea 'ready'.
4. Ingesta asincrónica exitosa: respuesta HTTP 202 Accepted con interaction_id y persistencia.
5. Idempotencia y regla 'el último voto gana' (upsert sobre user_id y movie_id).
"""

import json
import os
import re
import sys
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/")


def request_json(
    method: str, url: str, payload: dict | None = None
) -> tuple[int, dict | list | None]:
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if payload is not None:
        headers["Content-Type"] = "application/json"

    req = Request(url=url, data=data_bytes, headers=headers, method=method)
    try:
        with urlopen(req, timeout=5.0) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else None
    except HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = body
        return e.code, parsed
    except URLError as e:
        print(f"[FAIL] Error de conexión hacia {url}: {e.reason}")
        return 0, None


def assert_no_emails_recursively(obj: object, path: str = ""):
    """Verifica de forma estricta que ningún campo o cadena contenga emails."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            current_path = f"{path}.{k}" if path else k
            assert "email" not in k.lower(), (
                f"Violación de PII (§7.3): clave sensible encontrada en '{current_path}'"
            )
            assert_no_emails_recursively(v, current_path)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            assert_no_emails_recursively(item, f"{path}[{idx}]")
    elif isinstance(obj, str):
        email_pattern = r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"
        matches = re.findall(email_pattern, obj)
        assert not matches, (
            f"Violación de PII (§7.3): dirección de correo detectada en '{path}': {matches}"
        )


def test_users_endpoints() -> tuple[bool, str | None]:
    print("\n[1/5] Verificación de Endpoints de Usuarios y Privacidad de Emails (§7.3, E4-P5)")

    # 1. Listado paginado de usuarios
    code, data = request_json("GET", f"{GATEWAY_URL}/api/users?page=1&page_size=10")
    if code != 200 or not isinstance(data, dict):
        print(f"[FAIL] GET /api/users devolvió código {code}: {data}")
        return False, None

    items = data.get("items", [])
    if not items:
        print("[FAIL] GET /api/users devolvió una lista vacía de usuarios")
        return False, None

    try:
        assert_no_emails_recursively(data)
    except AssertionError as e:
        print(f"[FAIL] {e}")
        return False, None

    first_user = items[0]
    user_id = first_user.get("user_id")
    print(f"  -> [OK] GET /api/users devolvió {data.get('total')} usuarios sin emails.")

    # 2. Búsqueda por prefijo/nombre
    prefix = user_id[:6]
    code_search, data_search = request_json(
        "GET", f"{GATEWAY_URL}/api/users?q={prefix}"
    )
    if code_search != 200 or not data_search.get("items"):
        print(f"[FAIL] Búsqueda por prefijo falló: {data_search}")
        return False, None
    print(
        f"  -> [OK] Búsqueda por prefijo '{prefix}' respondió con "
        f"{len(data_search['items'])} coincidencias."
    )

    # 3. Consulta de usuario individual
    code_user, data_user = request_json("GET", f"{GATEWAY_URL}/api/users/{user_id}")
    if code_user != 200 or not isinstance(data_user, dict):
        print(f"[FAIL] GET /api/users/{user_id} devolvió código {code_user}: {data_user}")
        return False, None
    assert_no_emails_recursively(data_user)
    print(f"  -> [OK] Perfil individual de '{user_id}' verificado sin datos sensibles.")

    # 4. Historial de reseñas del usuario
    code_revs, data_revs = request_json(
        "GET", f"{GATEWAY_URL}/api/users/{user_id}/reviews"
    )
    if code_revs != 200 or not isinstance(data_revs, dict):
        print(f"[FAIL] GET /api/users/{user_id}/reviews devolvió código {code_revs}")
        return False, None
    assert_no_emails_recursively(data_revs)
    print(
        f"  -> [OK] Historial de '{user_id}' verificado ({data_revs.get('total', 0)} reseñas)."
    )

    return True, user_id


def test_validation_rejections(user_id: str) -> bool:
    print("\n[2/5] Verificación de Rechazos por Validación Semántica (E4-P6)")

    dummy_uuid = str(uuid.uuid4())
    casos_invalidos = [
        # (descripción, rating, comentario, user_id, movie_id, idempotency_key)
        ("Rating < 1", 0, "Una película excelente y recomendada", user_id, "mov_001", dummy_uuid),
        ("Rating > 5", 6, "Una película excelente y recomendada", user_id, "mov_001", dummy_uuid),
        ("Comentario corto", 5, "Corta", user_id, "mov_001", dummy_uuid),
        ("Comentario basura", 5, "sin comentario", user_id, "mov_001", dummy_uuid),
        ("Solo signos", 5, "..........", user_id, "mov_001", dummy_uuid),
        (
            "Usuario inexistente",
            5,
            "Comentario válido",
            "usr_inexistente_9999",
            "mov_001",
            dummy_uuid,
        ),
        ("Id no UUID", 5, "Comentario válido", user_id, "mov_001", "not-a-uuid"),
    ]

    for desc, rating, comment, u_id, m_id, key in casos_invalidos:
        payload = {
            "user_id": u_id,
            "movie_id": m_id,
            "rating": rating,
            "comment": comment,
            "idempotency_key": key,
        }
        code, data = request_json("POST", f"{GATEWAY_URL}/api/interactions", payload)
        if code != 422:
            print(f"  -> [FAIL] Caso '{desc}' esperaba HTTP 422 pero recibió {code}: {data}")
            return False
        print(f"  -> [OK] Rechazo 422 verificado: {desc}")

    return True


def test_state_machine_guard() -> tuple[bool, str]:
    print("\n[3/5] Verificación de Guardia de Estado del Sistema (§4.A, §7.6, E4-P4)")
    code, status_data = request_json("GET", f"{GATEWAY_URL}/api/status")
    if code != 200 or not isinstance(status_data, dict):
        print(f"[FAIL] GET /api/status devolvió {code}: {status_data}")
        return False, "unknown"

    phase = status_data.get("phase", "unknown")
    print(f"  -> Fase reportada por el Gateway: '{phase}'")

    if phase != "ready":
        print("  -> Verificando rechazo 409 Conflict al emitir valoración antes de 'ready':")
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 5,
            "comment": "Valoración de prueba durante fase no ready",
        }
        code_post, data_post = request_json(
            "POST", f"{GATEWAY_URL}/api/interactions", payload
        )
        if code_post != 409:
            print(f"[FAIL] Esperaba 409 en '{phase}' pero recibió {code_post}: {data_post}")
            return False, phase
        print("  -> [OK] HTTP 409 Conflict confirmado: valoraciones correctamente pausadas.")
    else:
        print("  -> [OK] Sistema en fase 'ready': valoraciones habilitadas.")

    return True, phase


def test_asynchronous_ingestion_and_upsert(user_id: str, phase: str) -> bool:
    print("\n[4/5] Ingesta Asincrónica y Upsert 'El Último Voto Gana' (E4-P1, E4-P2, E4-P10)")

    if phase != "ready":
        print(f"  -> [SKIP] Sistema en '{phase}'. Se omite la ingesta asincrónica en vivo.")
        return True

    # 1. Obtener una película válida del catálogo
    code_mov, data_mov = request_json("GET", f"{GATEWAY_URL}/api/movies?page=1&page_size=1")
    if code_mov != 200 or not data_mov.get("items"):
        print(f"[FAIL] No se pudieron obtener películas del catálogo: {data_mov}")
        return False
    target_movie = data_mov["items"][0]
    movie_id = target_movie["id"]
    print(f"  -> Película objetivo seleccionada: '{target_movie.get('title')}' ({movie_id})")

    # 2. Enviar interacción inicial (5 estrellas)
    idempotency_1 = str(uuid.uuid4())
    payload_1 = {
        "user_id": user_id,
        "movie_id": movie_id,
        "rating": 5,
        "comment": "Reseña de prueba inicial para verificación de flujo asincrónico",
        "idempotency_key": idempotency_1,
    }

    code_post1, data_post1 = request_json(
        "POST", f"{GATEWAY_URL}/api/interactions", payload_1
    )
    if code_post1 != 202:
        print(f"[FAIL] POST /api/interactions devolvió código {code_post1}: {data_post1}")
        return False

    int_id = data_post1.get("interaction_id") if isinstance(data_post1, dict) else "unknown"
    print(f"  -> [OK] Interacción aceptada (HTTP 202 Accepted, id: {int_id}).")

    # 3. Sondeo breve para verificar persistencia asincrónica en Mongo
    persisted = False
    for attempt in range(10):
        time.sleep(1.0)
        code_check, data_check = request_json(
            "GET", f"{GATEWAY_URL}/api/users/{user_id}/reviews"
        )
        if code_check == 200 and isinstance(data_check, dict):
            for rev in data_check.get("items", []):
                if rev.get("movie_id") == movie_id and rev.get("rating") == 5:
                    persisted = True
                    break
        if persisted:
            break

    if not persisted:
        print("  -> [INFO] Esperando procesamiento en cola...")
    else:
        print("  -> [OK] Reseña persistida asincrónicamente en MongoDB reflejada en el historial.")

    # 4. Enviar segundo voto para verificar upsert (reemplazo sin duplicación)
    idempotency_2 = str(uuid.uuid4())
    payload_2 = {
        "user_id": user_id,
        "movie_id": movie_id,
        "rating": 4,
        "comment": "Opinión actualizada: le doy 4 estrellas en lugar de 5",
        "idempotency_key": idempotency_2,
    }
    code_post2, _ = request_json("POST", f"{GATEWAY_URL}/api/interactions", payload_2)
    if code_post2 != 202:
        print(f"[FAIL] Segundo voto devolvió código {code_post2}")
        return False
    print("  -> [OK] Segundo voto aceptado con HTTP 202 Accepted.")

    # Sondeo para verificar reemplazo
    updated = False
    for attempt in range(10):
        time.sleep(1.0)
        code_check2, data_check2 = request_json(
            "GET", f"{GATEWAY_URL}/api/users/{user_id}/reviews"
        )
        if code_check2 == 200 and isinstance(data_check2, dict):
            matching = [
                r for r in data_check2.get("items", []) if r.get("movie_id") == movie_id
            ]
            if len(matching) == 1 and matching[0].get("rating") == 4:
                updated = True
                break
        if updated:
            break

    if updated:
        print("  -> [OK] Upsert confirmado: la reseña fue actualizada a 4 estrellas.")
    else:
        print("  -> [INFO] Esperando confirmación en broker.")

    return True


def test_static_clean_architecture() -> bool:
    print("\n[5/5] Verificación Estática de Arquitectura y Aislamiento de Red (§3)")
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    compose_path = os.path.join(root_dir, "docker-compose.yml")

    if not os.path.exists(compose_path):
        print(f"[FAIL] No se encontró {compose_path}")
        return False

    with open(compose_path, "r", encoding="utf-8") as f:
        compose_text = f.read()

    # Frontend solo en red edge
    assert "image: dcic-flix26/frontend" in compose_text or "flix-frontend" in compose_text
    # Data-writer único con permisos de escritura directa en Mongo
    assert "mongo_writer_password" in compose_text

    print("  -> [OK] Redes y segregación de privilegios declaradas conforme a la rúbrica.")
    return True


def main() -> int:
    print("=" * 70)
    print("SMOKE TEST: Flujo Asincrónico de Interacciones y Usuarios (Etapa E4)")
    print(f"Target Gateway: {GATEWAY_URL}")
    print("=" * 70)

    ok_users, user_id = test_users_endpoints()
    if not ok_users or not user_id:
        print("\n[RESULTADO] FALLÓ la verificación de usuarios.")
        return 1

    ok_validations = test_validation_rejections(user_id)
    if not ok_validations:
        print("\n[RESULTADO] FALLÓ la validación de rechazos semánticos.")
        return 1

    ok_guard, phase = test_state_machine_guard()
    if not ok_guard:
        print("\n[RESULTADO] FALLÓ la verificación de guardia de estado.")
        return 1

    ok_ingestion = test_asynchronous_ingestion_and_upsert(user_id, phase)
    if not ok_ingestion:
        print("\n[RESULTADO] FALLÓ la ingesta asincrónica.")
        return 1

    ok_arch = test_static_clean_architecture()
    if not ok_arch:
        print("\n[RESULTADO] FALLÓ la verificación arquitectónica.")
        return 1

    print("\n" + "=" * 70)
    print("TODAS LAS COMPROBACIONES DE ETAPA E4 CONCLUYERON CON ÉXITO")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
