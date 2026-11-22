#!/usr/bin/env python3
"""
scripts/test_catalog_flow.py

Script de validación de punta a punta (e2e) del flujo de Catálogo (E3a)
a través del API Gateway / Nginx Frontend.

Verifica:
1. Conectividad y estado general (/api/status).
2. Listado de géneros (/api/genres).
3. Paginación de catálogo (/api/movies?page=1&page_size=24).
4. Filtrado por género (/api/movies?genre=Action).
5. Búsqueda por título con texto anclado (/api/movies?title_search=The).
6. Ficha de detalle de película (/api/movies/{id}).
7. Críticas de la audiencia (/api/movies/{id}/reviews) verificando omisión de emails.
8. Mapeo de errores 404 ante ID inexistente.
9. No exposición de rutas administrativas (/api/audit).
"""

import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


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
        except Exception:
            parsed = body
        return e.code, parsed
    except URLError as e:
        print(f"[FAIL] Error de conexión hacia {url}: {e.reason}")
        sys.exit(1)


def main() -> int:
    base_url = os.getenv("GATEWAY_URL", "http://localhost:8080/api").rstrip("/")
    print("=" * 70)
    print(f"DCIC-Flix26: Validación e2e de Flujo de Catálogo ({base_url})")
    print("=" * 70)

    # 1. Estado del sistema
    print("\n1. Verificando estado del sistema...")
    status_code, data = get_json(f"{base_url}/status")
    if status_code != 200 or not isinstance(data, dict):
        print(f"[FAIL] /status retornó {status_code}: {data}")
        return 1
    print(f"[OK] Estado recibido: fase={data.get('phase')}, gateway={data.get('gateway')}")

    # 2. Géneros
    print("\n2. Verificando listado de géneros...")
    status_code, genres = get_json(f"{base_url}/genres")
    if status_code != 200 or not isinstance(genres, list) or len(genres) == 0:
        print(f"[FAIL] /genres retornó {status_code}: {genres}")
        return 1
    print(f"[OK] {len(genres)} géneros disponibles: {genres[:5]}...")

    # 3. Paginación de catálogo
    print("\n3. Verificando paginación del catálogo (/api/movies?page=1&page_size=24)...")
    status_code, page_data = get_json(f"{base_url}/movies?page=1&page_size=24")
    if status_code != 200 or not isinstance(page_data, dict):
        print(f"[FAIL] /movies retornó {status_code}: {page_data}")
        return 1
    items = page_data.get("items", [])
    total = page_data.get("total", 0)
    if not items or total == 0:
        print(f"[FAIL] El catálogo está vacío: total={total}")
        return 1
    sample_movie = items[0]
    movie_id = sample_movie.get("id")
    print(f"[OK] Catálogo paginado: {len(items)} items en página 1, total={total} películas.")
    print(f"     Película testigo: '{sample_movie.get('title')}' (id={movie_id})")

    # 4. Filtrado por género
    print("\n4. Verificando filtro por género (/api/movies?genre=Action)...")
    status_code, action_data = get_json(f"{base_url}/movies?genre=Action&page=1&page_size=5")
    if status_code != 200 or not isinstance(action_data, dict):
        print(f"[FAIL] /movies?genre=Action retornó {status_code}: {action_data}")
        return 1
    action_items = action_data.get("items", [])
    if not action_items:
        print("[FAIL] No se recuperaron películas para el género Action.")
        return 1
    print(f"[OK] Filtro por género exitoso: {len(action_items)} películas de Acción recuperadas.")

    # 5. Búsqueda por título
    print("\n5. Verificando búsqueda por título (/api/movies?title_search=The)...")
    status_code, search_data = get_json(f"{base_url}/movies?title_search=The&page=1&page_size=5")
    if status_code != 200 or not isinstance(search_data, dict):
        print(f"[FAIL] Búsqueda retornó {status_code}: {search_data}")
        return 1
    search_items = search_data.get("items", [])
    if not search_items:
        print("[FAIL] No se recuperaron películas para la búsqueda 'The'.")
        return 1
    print(
        f"[OK] Búsqueda completada: {len(search_items)} resultados para 'The' "
        f"(total={search_data.get('total')})."
    )

    # 6. Ficha de detalle
    print(f"\n6. Verificando ficha de detalle (/api/movies/{movie_id})...")
    status_code, detail = get_json(f"{base_url}/movies/{movie_id}")
    if status_code != 200 or not isinstance(detail, dict):
        print(f"[FAIL] Detalle de película {movie_id} retornó {status_code}: {detail}")
        return 1
    print(
        f"[OK] Detalle recuperado: '{detail.get('title')}', año={detail.get('year')}, "
        f"director={detail.get('directors')}"
    )

    # 7. Críticas de la audiencia
    print(f"\n7. Verificando críticas de la audiencia (/api/movies/{movie_id}/reviews)...")
    status_code, reviews_data = get_json(
        f"{base_url}/movies/{movie_id}/reviews?page=1&page_size=10&sort_by=date&sort_dir=desc"
    )
    if status_code != 200 or not isinstance(reviews_data, dict):
        print(f"[FAIL] Críticas retornaron {status_code}: {reviews_data}")
        return 1
    rev_items = reviews_data.get("items", [])
    for r in rev_items:
        if "user_email" in r:
            print("[FAIL] Violación de privacidad: 'user_email' expuesto en la respuesta pública.")
            return 1
    print(
        f"[OK] Consulta de críticas exitosa (total={reviews_data.get('total')}). "
        f"Privacidad de email preservada."
    )

    # 8. Mapeo de errores 404
    print("\n8. Verificando respuesta 404 para película inexistente...")
    status_code, error_data = get_json(f"{base_url}/movies/nonexistent_id_99999")
    if status_code != 404:
        print(f"[FAIL] Se esperaba 404 y se obtuvo {status_code}: {error_data}")
        return 1
    print("[OK] Error 404 retornado correctamente ante película inexistente.")

    # 9. No exposición de rutas administrativas
    print("\n9. Verificando no exposición de rutas de auditoría (/api/audit)...")
    status_code, _ = get_json(f"{base_url}/audit")
    if status_code != 404:
        print(f"[FAIL] /api/audit no retornó 404 (obtenido: {status_code})")
        return 1
    print("[OK] Ruta /api/audit no expuesta por el gateway (404 Not Found).")

    print("\n" + "=" * 70)
    print("Flujo de Catálogo (E3a) VALIDADO EXITOSAMENTE")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
