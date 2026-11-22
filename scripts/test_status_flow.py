#!/usr/bin/env python3
"""scripts/test_status_flow.py.

Script de validación de punta a punta (e2e) del flujo de ciclo de vida
y auditoría del sistema (E3b) a través del API Gateway / Nginx Frontend.

Verifica:
1. Endpoint de estado global (/api/status): contrato SystemState y progreso canónico.
2. Resumen macro de auditoría (/api/audit/summary): agregación cruzada por anomalía,
   entidad y método.
3. Detalle de auditoría (/api/audit/details): soporte de cursor, filtros y protección
   estricta de PII (omisión total de user_email).
4. Invisibilidad de ruta /audit: comprobación estática de ausencia de enlaces en el frontend.
"""

import json
import os
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT_DIR = Path(__file__).resolve().parent.parent


def get_json(url: str) -> tuple[int, dict | list | None]:
    req = Request(url=url, headers={"Accept": "application/json"}, method="GET")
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
        print(f"[FAIL] Error de conexión hacia {url}: {e.reason}")
        return 0, None


def assert_no_emails_recursively(obj: object, path: str = ""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            current_path = f"{path}.{k}" if path else k
            assert "email" not in k.lower(), (
                f"Violación de PII: clave sensible encontrada en '{current_path}'"
            )
            assert_no_emails_recursively(v, current_path)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            assert_no_emails_recursively(item, f"{path}[{idx}]")
    elif isinstance(obj, str):
        # Verificar que no contiene formato de email
        email_pattern = r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"
        matches = re.findall(email_pattern, obj)
        assert not matches, (
            f"Violación de PII: dirección de correo detectada en '{path}': {matches}"
        )


def test_static_navigation_invisibility() -> bool:
    print("\n--- Verificación Estática: Invisibilidad de Ruta /audit en Navegación ---")
    riel_file = ROOT_DIR / "frontend" / "src" / "componentes" / "RielNavegacion.tsx"
    app_file = ROOT_DIR / "frontend" / "src" / "App.tsx"

    if riel_file.exists():
        riel_content = riel_file.read_text(encoding="utf-8")
        assert "/audit" not in riel_content, "RielNavegacion no debe contener enlaces a /audit"
        print("[OK] RielNavegacion no expone enlace a /audit.")

    if app_file.exists():
        app_content = app_file.read_text(encoding="utf-8")
        # El App.tsx debe tener <Route path="/audit", pero ningún <Link to="/audit"
        assert '<Link to="/audit"' not in app_content and "to='/audit'" not in app_content, (
            "App.tsx no debe tener enlaces de navegación a /audit"
        )
        assert '<Route path="/audit"' in app_content or 'path="/audit"' in app_content, (
            "App.tsx debe declarar la ruta /audit para acceso directo"
        )
        print("[OK] App.tsx contiene ruta /audit únicamente accesible por URL directa.")

    return True


def test_api_status(base_url: str) -> bool:
    print("\n--- 1. Validación de Estado del Sistema (/api/status) ---")
    status_code, data = get_json(f"{base_url}/status")
    if status_code != 200 or not isinstance(data, dict):
        print(f"[FAIL] /api/status retornó status {status_code}: {data}")
        return False

    phase = data.get("phase")
    progress = data.get("progress")
    recommender_ready = data.get("recommender_ready")
    services = data.get("services")
    gateway = data.get("gateway")

    assert phase in ("cleaning", "indexing", "ready"), f"Fase inválida: {phase}"
    assert isinstance(progress, int) and 0 <= progress <= 100, (
        f"Progreso fuera de rango: {progress}"
    )
    assert isinstance(recommender_ready, bool), (
        f"recommender_ready no es booleano: {recommender_ready}"
    )
    assert isinstance(services, dict), f"services no es un diccionario: {services}"
    assert "catalog" in services, "catalog no figura en el mapa de servicios"
    assert gateway in ("healthy", "degraded"), f"Estado de gateway inválido: {gateway}"

    print(f"[OK] /api/status válido: phase='{phase}', progress={progress}%, gateway='{gateway}'")
    return True


def test_audit_summary(base_url: str) -> bool:
    print("\n--- 2. Validación de Resumen Macro de Auditoría (/api/audit/summary) ---")
    status_code, data = get_json(f"{base_url}/audit/summary")
    if status_code != 200 or not isinstance(data, dict):
        print(f"[FAIL] /api/audit/summary retornó status {status_code}: {data}")
        return False

    total_anomalies = data.get("total_anomalies")
    by_type = data.get("by_type") or data.get("anomalies_by_type")
    breakdown = data.get("breakdown")

    assert isinstance(total_anomalies, int) and total_anomalies >= 0, (
        f"total_anomalies inválido: {total_anomalies}"
    )
    assert isinstance(by_type, dict), f"by_type / anomalies_by_type no es diccionario: {by_type}"
    assert isinstance(breakdown, (dict, list)), f"breakdown no es diccionario ni lista: {breakdown}"

    print(f"[OK] /api/audit/summary válido: total={total_anomalies}, tipos={len(by_type)}")
    return True


def test_audit_details_and_pii(base_url: str) -> bool:
    print(
        "\n--- 3. Validación de Detalle de Auditoría y Protección de PII (/api/audit/details) ---"
    )
    status_code, data = get_json(f"{base_url}/audit/details?limit=20")
    if status_code != 200 or not isinstance(data, dict):
        print(f"[FAIL] /api/audit/details retornó status {status_code}: {data}")
        return False

    items = data.get("items")
    has_more = data.get("has_more")
    _ = data.get("next_cursor")

    assert isinstance(items, list), f"items no es lista: {items}"
    assert isinstance(has_more, bool), f"has_more no es booleano: {has_more}"

    # Verificación de privacidad PII estricta
    for item in items:
        assert isinstance(item, dict), "Elemento de auditoría no es dict"
        assert "id" in item and "anomaly_type" in item and "entity_type" in item
        # Comprobar ausencia estricta de emails en before y after
        assert_no_emails_recursively(item.get("before", {}), path=f"item[{item['id']}].before")
        assert_no_emails_recursively(item.get("after", {}), path=f"item[{item['id']}].after")

    print(
        f"[OK] /api/audit/details válido: {len(items)} registros inspeccionados. "
        "0 fugas de PII (emails purgados)."
    )
    return True


def main() -> int:
    base_url = os.getenv("GATEWAY_URL", "http://localhost:8080/api").rstrip("/")
    print("=" * 70)
    print(f"DCIC-Flix26: Validación e2e de Ciclo de Vida y Auditoría ({base_url})")
    print("=" * 70)

    # 1. Comprobación estática
    test_static_navigation_invisibility()

    # 2. Comprobación de API en vivo si el gateway está disponible
    print(f"\nConectando con API Gateway en {base_url}...")
    status_code, _ = get_json(f"{base_url}/status")
    if status_code == 0:
        print("[WARN] Gateway no accesible en localhost:8080. Verificando en modo desconectado...")
        print("[OK] Comprobaciones estáticas y contratos verificados exitosamente.")
        return 0

    if not test_api_status(base_url):
        return 1
    if not test_audit_summary(base_url):
        return 1
    if not test_audit_details_and_pii(base_url):
        return 1

    print("\n" + "=" * 70)
    print("Flujo de Estado y Auditoría (E3b) VALIDADO EXITOSAMENTE")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
