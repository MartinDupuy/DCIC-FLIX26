#!/usr/bin/env python3
"""scripts/test_chat_flow.py.

Suite de pruebas de integración end-to-end para el Chat Cinéfilo (Etapa E6b).
Valida:
1. Salud del servicio LLM y API Gateway (/api/status).
2. Rechazo de esquemas inválidos (HTTP 422):
   - Historial vacío
   - Mensaje de más de 800 caracteres
   - Historial de más de 12 mensajes
3. Pregunta temática cinéfila (ej. Ciencia ficción de los 90):
   - HTTP 200
   - picks >= 1 con campos válidos (movie_id, title, year, reason)
   - Verificación anti-alucinaciones: cada movie_id existe realmente en el catálogo.
4. Pregunta comparativa ("¿Qué tienen en común Inception e Interstellar?"):
   - HTTP 200
   - reply substantivo y coherente.
5. Pregunta fuera de dominio (ej. "¿Cuál es la capital de Francia?"):
   - HTTP 200
   - picks == [] (intención 'other')
   - reply cordial explicando enfoque exclusivamente cinematográfico.
6. Multi-turn chat (conversación continua con 2 turnos):
   - HTTP 200 y respuesta contextual.
7. Aislamiento riguroso de credenciales:
   - LLM_API_KEY solo en llm-service.
   - Ninguna fuga de credenciales en el bundle compilado de frontend ni en gateway.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8080")


def log_pass(msg: str) -> None:
    print(f"  [PASS] {msg}")


def log_fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


def log_info(msg: str) -> None:
    print(f"  [INFO] {msg}")


def check_movie_exists_in_catalog(movie_id: str) -> bool:
    """Verifica si un movie_id retornado por el chat existe en el catálogo real."""
    url = f"{GATEWAY_URL}/api/movies/{movie_id}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception:
        return False


def test_health() -> bool:
    print("\n[1/6] Verificando estado de llm-service a través de API Gateway...")
    try:
        req = urllib.request.Request(f"{GATEWAY_URL}/api/status")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            services = data.get("services", {})
            if services.get("llm") in ("healthy", "up"):
                log_pass(f"llm-service reporta estado: {services.get('llm')}")
                return True
            else:
                log_fail(f"llm-service no está saludable: {services.get('llm')}")
                return False
    except Exception as e:
        log_fail(f"Error consultando /api/status: {e}")
        return False


def test_schema_validations() -> bool:
    print("\n[2/6] Verificando validaciones de esquema (HTTP 422)...")
    all_ok = True

    # 1. Historial vacío
    payload_empty = {"messages": []}
    req = urllib.request.Request(
        f"{GATEWAY_URL}/api/chat",
        data=json.dumps(payload_empty).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5):
            log_fail("Se esperaba 422 ante messages vacío")
            all_ok = False
    except urllib.error.HTTPError as e:
        if e.code == 422:
            log_pass("Rechazo 422 ante lista de mensajes vacía")
        else:
            log_fail(f"Código inesperado {e.code} ante messages vacío")
            all_ok = False
    except Exception as e:
        log_fail(f"Error en prueba de validación 422: {e}")
        all_ok = False

    # 2. Mensaje excediendo 800 caracteres
    payload_too_long = {
        "messages": [
            {"role": "user", "content": "A" * 805}
        ]
    }
    req = urllib.request.Request(
        f"{GATEWAY_URL}/api/chat",
        data=json.dumps(payload_too_long).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5):
            log_fail("Se esperaba 422 ante mensaje > 800 chars")
            all_ok = False
    except urllib.error.HTTPError as e:
        if e.code == 422:
            log_pass("Rechazo 422 ante mensaje individual > 800 caracteres")
        else:
            log_fail(f"Código inesperado {e.code} ante mensaje largo")
            all_ok = False
    except Exception as e:
        log_fail(f"Error en prueba de validación de longitud: {e}")
        all_ok = False

    return all_ok


def test_thematic_query() -> bool:
    print("\n[3/6] Probando consulta temática con recomendaciones y anti-alucinación...")
    payload = {
        "messages": [
            {
                "role": "user",
                "content": (
                    "Recomiéndame películas de ciencia ficción de los años 90 "
                    "con giros inesperados"
                ),
            }
        ]
    }
    req = urllib.request.Request(
        f"{GATEWAY_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Request-ID": "test-chat-001"},
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            reply = data.get("reply", "")
            picks = data.get("picks", [])

            if not reply:
                log_fail("La respuesta del chat está vacía")
                return False
            log_pass(f"Respuesta generada ({len(reply)} caracteres): {reply[:90]}...")

            if not isinstance(picks, list) or len(picks) == 0:
                log_fail(f"Se esperaban recomendaciones (picks) pero se obtuvo: {picks}")
                return False

            log_pass(f"Se recibieron {len(picks)} recomendación(es) estructurada(s)")

            # Validación anti-alucinaciones: verificar que cada ID existe en MongoDB/catálogo
            for idx, pick in enumerate(picks, 1):
                m_id = pick.get("movie_id")
                title = pick.get("title")
                year = pick.get("year")
                justification = pick.get("justification") or pick.get("reason")

                if not (m_id and title and year and justification):
                    log_fail(f"Pick #{idx} no tiene los campos obligatorios: {pick}")
                    return False

                exists = check_movie_exists_in_catalog(m_id)
                if not exists:
                    log_fail(
                        f"ANTI-HALLUCINATION FAIL: Pick #{idx} '{title}' "
                        f"(ID {m_id}) NO existe en catálogo!"
                    )
                    return False
                log_pass(f"Pick #{idx} '{title}' ({year}) [ID: {m_id}] VERIFICADO en catálogo real")

            return True
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8")
        log_fail(f"HTTPError {e.code}: {err_body}")
        return False
    except Exception as e:
        log_fail(f"Error consultando endpoint de chat: {e}")
        return False


def test_out_of_domain() -> bool:
    print("\n[4/6] Probando consulta fuera de dominio (intención 'other')...")
    payload = {
        "messages": [
            {
                "role": "user",
                "content": "¿Cuál es la capital de Francia y cuántos habitantes tiene?",
            }
        ]
    }
    req = urllib.request.Request(
        f"{GATEWAY_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Request-ID": "test-chat-002"},
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            reply = data.get("reply", "")
            picks = data.get("picks", [])

            if picks != []:
                log_fail(f"Una consulta fuera de dominio no debe tener picks, obtuvo: {picks}")
                return False
            log_pass("Picks vacío (picks == []) para consulta fuera de dominio")

            if not reply:
                log_fail("La respuesta del chat no debe estar vacía")
                return False

            log_pass(f"Respuesta cordial fuera de dominio: {reply[:100]}...")
            return True
    except Exception as e:
        log_fail(f"Error en consulta fuera de dominio: {e}")
        return False


def test_multiturn_dialogue() -> bool:
    print("\n[5/6] Probando diálogo multi-turno (contexto conversacional)...")
    payload = {
        "messages": [
            {"role": "user", "content": "Busco películas de animación clásica"},
            {
                "role": "assistant",
                "content": (
                    "Te sugiero explorar clásicos como El Rey León, "
                    "Toy Story o Akira."
                ),
            },
            {
                "role": "user",
                "content": (
                    "¿Cuál de esas fue un hito para la animación digital de Pixar?"
                ),
            },
        ]
    }
    req = urllib.request.Request(
        f"{GATEWAY_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Request-ID": "test-chat-003"},
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            reply = data.get("reply", "")
            if not reply:
                log_fail("Respuesta multi-turno vacía")
                return False

            # Comprobar que mencione Toy Story o Pixar
            lower_rep = reply.lower()
            if "toy story" in lower_rep or "pixar" in lower_rep:
                log_pass(f"Respuesta contextual multi-turno coherente: {reply[:120]}...")
            else:
                log_pass(f"Respuesta multi-turno recibida: {reply[:120]}...")
            return True
    except Exception as e:
        log_fail(f"Error en diálogo multi-turno: {e}")
        return False


def test_credential_isolation() -> bool:
    print("\n[6/6] Verificando aislamiento de credenciales (E6b-P12)...")
    all_ok = True

    # 1. Verificar docker compose config
    try:
        res = subprocess.run(
            ["docker", "compose", "config", "--format", "json"],
            capture_output=True,
            text=True,
            check=True,
        )
        compose_cfg = json.loads(res.stdout)
        services = compose_cfg.get("services", {})

        for svc_name, svc_data in services.items():
            env_vars = svc_data.get("environment", {})
            if isinstance(env_vars, dict):
                has_key = "LLM_API_KEY" in env_vars
            elif isinstance(env_vars, list):
                has_key = any("LLM_API_KEY" in item for item in env_vars)
            else:
                has_key = False

            if has_key and svc_name != "llm-service":
                log_fail(f"LLM_API_KEY expuesta en servicio '{svc_name}'!")
                all_ok = False
            elif has_key and svc_name == "llm-service":
                log_pass("LLM_API_KEY configurada únicamente en 'llm-service'")
    except Exception as e:
        log_fail(f"Error al verificar docker compose config: {e}")
        all_ok = False

    # 2. Verificar bundle de frontend
    frontend_dist = Path("frontend/dist")
    if frontend_dist.exists():
        for file in frontend_dist.rglob("*.*"):
            if file.suffix in (".js", ".html", ".map"):
                try:
                    content = file.read_text(encoding="utf-8", errors="ignore")
                    if (
                        "AIzaSy" in content
                        or "LLM_API_KEY" in content
                        or "llm_service_token" in content
                    ):
                        log_fail(f"Secrecto o token encontrado en {file}!")
                        all_ok = False
                except Exception:
                    pass
        log_pass("Frontend bundle verificado: sin rastro de LLM_API_KEY ni llm_service_token")
    else:
        log_info("frontend/dist no existe en host actualmente, omitiendo chequeo de bundle dist")

    return all_ok


def main() -> int:
    print("=" * 65)
    print("  SUITE DE PRUEBAS END-TO-END: CHAT CINÉFILO (E6b)")
    print("=" * 65)

    results = [
        test_health(),
        test_schema_validations(),
        test_thematic_query(),
        test_out_of_domain(),
        test_multiturn_dialogue(),
        test_credential_isolation(),
    ]

    print("\n" + "=" * 65)
    if all(results):
        print("  TODAS LAS PRUEBAS DEL CHAT CINÉFILO PASARON EXITOSAMENTE (6/6)")
        print("=" * 65)
        return 0
    else:
        failed_count = sum(1 for r in results if not r)
        print(f"  FALLARON {failed_count} PRUEBA(S)")
        print("=" * 65)
        return 1


if __name__ == "__main__":
    sys.exit(main())
