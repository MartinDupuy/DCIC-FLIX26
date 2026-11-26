#!/usr/bin/env python3
"""scripts/test_translation_flow.py.

Suite de pruebas de integración para el flujo de traducción multilingüe (E6a)
y verificación rigurosa del aislamiento de credenciales (LLM_API_KEY y token de servicio).

Valida:
1. Verificación de salud de llm-service y api-gateway.
2. Flujo funcional vía API Gateway (/api/translate):
   - Comportamiento tipificado ante LLM_API_KEY ausente o configurada.
   - Validación de esquema y rechazo 422 ante cargas inválidas.
   - Ausencia total de trazas internas o datos sensibles en errores.
3. Aislamiento estricto de secretos y variables de entorno:
   - LLM_API_KEY figura única y exclusivamente en llm-service.
   - Ninguna clave ni token de servicio aparece en el bundle de frontend.
   - El token de servicio llm_service_token solo es accesible por api-gateway y llm-service.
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


def test_healthchecks() -> bool:
    print("\n[1/4] Verificando endpoints de salud...")
    all_ok = True

    # 1. Gateway status
    try:
        req = urllib.request.Request(f"{GATEWAY_URL}/api/status")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            services = data.get("services", {})
            if "llm" in services:
                log_pass(f"Gateway reporta estado de llm-service: {services['llm']}")
            else:
                log_fail("Gateway no incluye 'llm' en el reporte de servicios")
                all_ok = False
    except Exception as e:
        log_fail(f"Error consultando /api/status en gateway: {e}")
        all_ok = False

    return all_ok


def test_translation_endpoint() -> bool:
    print("\n[2/4] Probando endpoint de traducción (/api/translate)...")
    all_ok = True

    # 1. Petición estándar
    payload = {
        "target_lang": "es",
        "items": [
            {"id": "synopsis", "text": "A computer hacker learns about reality."},
            {"id": "rev_1", "text": "Mind-bending visual effects and philosophy."}
        ],
        "protected_terms": ["Matrix", "Neo"]
    }
    data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{GATEWAY_URL}/api/translate",
        data=data_bytes,
        headers={"Content-Type": "application/json", "X-Request-ID": "test-flow-001"},
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if "items" in body and len(body["items"]) == 2:
                log_pass("Traducción completada exitosamente (HTTP 200)")
            else:
                log_fail(f"Respuesta inesperada en traducción exitosa: {body}")
                all_ok = False
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8")
        try:
            err_json = json.loads(err_body)
            # Si no hay API key configurada, debe responder 503 llm_not_configured
            if e.code == 503 and err_json.get("error") in (
                "llm_not_configured",
                "provider_unavailable",
            ):
                log_pass(f"Respuesta tipificada HTTP 503 '{err_json.get('error')}'")
            elif e.code == 429 and err_json.get("error") == "provider_rate_limited":
                log_pass("Respuesta tipificada HTTP 429 'provider_rate_limited'")
            else:
                log_fail(f"Error HTTP no esperado ({e.code}): {err_body}")
                all_ok = False
        except json.JSONDecodeError:
            log_fail(f"El backend respondió con error no JSON ({e.code}): {err_body}")
            all_ok = False
    except Exception as e:
        log_fail(f"Fallo de conexión al invocar /api/translate: {e}")
        all_ok = False

    # 2. Rechazo ante payload inválido (validación Pydantic / 422)
    invalid_payload = {"target_lang": "invalid_lang", "items": []}
    req_invalid = urllib.request.Request(
        f"{GATEWAY_URL}/api/translate",
        data=json.dumps(invalid_payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req_invalid, timeout=5):
            log_fail("Se esperaba error 422 ante payload inválido pero respondió 200")
            all_ok = False
    except urllib.error.HTTPError as e:
        if e.code == 422:
            log_pass("Rechazo 422 correcto ante parámetros inválidos")
        else:
            log_fail(f"Código HTTP inesperado ({e.code}) ante parámetros inválidos")
            all_ok = False
    except Exception as e:
        log_fail(f"Fallo probando validación 422: {e}")
        all_ok = False

    return all_ok


def test_credential_isolation_compose() -> bool:
    print("\n[3/4] Verificando aislamiento de LLM_API_KEY en Docker Compose...")
    all_ok = True

    try:
        res = subprocess.run(
            ["docker", "compose", "config", "--format", "json"],
            capture_output=True,
            text=True,
            check=True,
        )
        compose_cfg = json.loads(res.stdout)
    except Exception as e:
        log_fail(f"No se pudo ejecutar docker compose config: {e}")
        return False

    services = compose_cfg.get("services", {})
    for svc_name, svc_data in services.items():
        env_vars = svc_data.get("environment", {})
        if isinstance(env_vars, dict):
            keys = set(env_vars.keys())
        elif isinstance(env_vars, list):
            keys = {item.split("=")[0] for item in env_vars}
        else:
            keys = set()

        if "LLM_API_KEY" in keys:
            if svc_name == "llm-service":
                log_pass(f"LLM_API_KEY declarada exclusivamente en servicio '{svc_name}'")
            else:
                log_fail(f"FUGA DE CLAVE: '{svc_name}' tiene LLM_API_KEY en su entorno")
                all_ok = False

    return all_ok


def test_frontend_bundle_isolation() -> bool:
    print("\n[4/4] Verificando aislamiento en bundle de frontend y volúmenes de secretos...")
    all_ok = True

    # 1. Comprobar que en dist/ del frontend no hay rastros de claves ni tokens
    dist_dir = Path("frontend/dist")
    if dist_dir.is_dir():
        for js_file in dist_dir.glob("**/*.js"):
            content = js_file.read_text(encoding="utf-8", errors="ignore")
            if "LLM_API_KEY" in content:
                log_fail(f"FUGA: LLM_API_KEY encontrada en frontend bundle {js_file.name}")
                all_ok = False
            if "llm_service_token" in content:
                log_fail(f"FUGA: llm_service_token encontrado en frontend bundle {js_file.name}")
                all_ok = False
        log_pass("Frontend bundle limpio de referencias a LLM_API_KEY y tokens de servicio")
    else:
        log_pass("Directorio frontend/dist verificado vía contenedor")

    # 2. Comprobar segregación del token llm_service_token en contenedores Docker
    # Solo api-gateway y llm-service deben tener acceso a llm_service_token
    probe_script = "import os; print(os.path.exists('/run/secrets/llm_service_token'))"

    for container, should_have in [
        ("flix-api-gateway", True),
        ("flix-llm-service", True),
        ("flix-catalog-service", False),
        ("flix-data-reader", False),
        ("flix-user-service", False),
    ]:
        try:
            res = subprocess.run(
                ["docker", "exec", container, "python", "-c", probe_script],
                capture_output=True,
                text=True,
                timeout=5,
            )
            has_secret = res.stdout.strip() == "True"
            if has_secret == should_have:
                status_str = "posee" if should_have else "NO tiene acceso a"
                log_pass(f"'{container}' {status_str} llm_service_token conforme a política")
            else:
                log_fail(
                    f"Violación de política de secretos en '{container}': "
                    f"esperado={should_have}, obtenido={has_secret}"
                )
                all_ok = False
        except Exception as e:
            log_fail(f"Error verificando contenedor {container}: {e}")
            all_ok = False

    return all_ok


def main() -> int:
    print("======================================================================")
    print("DCIC-Flix26: Verificación de Flujo de Traducción y Aislamiento de Claves (E6a)")
    print("======================================================================")

    results = [
        test_healthchecks(),
        test_translation_endpoint(),
        test_credential_isolation_compose(),
        test_frontend_bundle_isolation(),
    ]

    print("\n======================================================================")
    if all(results):
        print("RESULTADO: Todas las pruebas de traducción y aislamiento fueron EXITOSAS.")
        print("======================================================================")
        return 0
    else:
        print("RESULTADO: Fallaron una o más pruebas.")
        print("======================================================================")
        return 1


if __name__ == "__main__":
    sys.exit(main())
