#!/usr/bin/env python3
"""scripts/measure_recommender_latency.py.

Script de medición cuantitativa y reproducible de latencia extremo a extremo
del motor de recomendaciones y películas similares a través del API Gateway.

Requisitos de E5 (Commit 12):
- Biblioteca estándar de Python únicamente (http.client, urllib, statistics, etc.).
- Conexión HTTP persistente (keep-alive) reutilizada entre peticiones.
- Descarte explícito de peticiones de calentamiento (warm-up).
- Muestreo representativo de usuarios (con historial y cold-start) y películas.
- Medición de percentiles: p50, p95, p99 y máximo (ms).
- Terminación con código distinto de cero (1) si el p99 es >= 100 ms.
"""

import argparse
import http.client
import json
import statistics
import sys
import time
import urllib.request

DEFAULT_HOST = "localhost"
DEFAULT_PORT = 8080
DEFAULT_WARMUP = 15
DEFAULT_SAMPLES_PER_ENDPOINT = 100
P99_THRESHOLD_MS = 100.0


def calculate_percentile(sorted_data: list[float], percentile: float) -> float:
    """Calcula el percentil exacto (0-100) sobre una lista ordenada de valores."""
    if not sorted_data:
        return 0.0
    if len(sorted_data) == 1:
        return sorted_data[0]
    # Usar statistics.quantiles si n >= 2
    if percentile == 50.0:
        return statistics.median(sorted_data)
    # Interpolación lineal estándar para percentiles arbitrarios
    k = (len(sorted_data) - 1) * (percentile / 100.0)
    f = int(k)
    c = f + 1
    if c >= len(sorted_data):
        return sorted_data[-1]
    d = k - f
    return sorted_data[f] + d * (sorted_data[c] - sorted_data[f])


def sample_catalog_and_users(host: str, port: int) -> tuple[list[str], list[str]]:
    """Obtiene una muestra de IDs de películas y usuarios reales desde la API."""
    base_url = f"http://{host}:{port}"

    # 1. Muestra de películas
    movies_url = f"{base_url}/api/movies?page=1&limit=50"
    try:
        with urllib.request.urlopen(movies_url, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            movie_ids = [m["id"] for m in data.get("items", []) if "id" in m]
    except Exception as e:
        print(f"[WARN] No se pudieron cargar películas desde {movies_url}: {e}")
        movie_ids = ["573a13e6f29313caabdc6a9a"]

    # 2. Muestra de usuarios
    users_url = f"{base_url}/api/users?page=1&limit=50"
    try:
        with urllib.request.urlopen(users_url, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            user_ids = [u["user_id"] for u in data.get("items", []) if "user_id" in u]
    except Exception as e:
        print(f"[WARN] No se pudieron cargar usuarios desde {users_url}: {e}")
        user_ids = ["usr_0001"]

    # Incluir IDs cold-start y desconocidos para evaluar rutas alternativas
    user_ids.extend(["unknown_user_cold", "usr_9999_test"])
    movie_ids.extend(["unknown_movie_cold", "movie_isolated_test"])

    return movie_ids, user_ids


class PersistentHttpClient:
    """Cliente HTTP con conexión persistente (keep-alive) y reconexión automática."""

    def __init__(self, host: str, port: int, timeout: float = 5.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.conn = http.client.HTTPConnection(host, port, timeout=timeout)

    def get(self, path: str) -> tuple[int, float]:
        """Envía GET midiendo el tiempo de respuesta en milisegundos."""
        headers = {"Accept": "application/json", "Connection": "keep-alive"}
        for attempt in range(2):
            try:
                t0 = time.perf_counter()
                self.conn.request("GET", path, headers=headers)
                resp = self.conn.getresponse()
                resp.read()  # Consumir el cuerpo completo para liberar el socket
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                return resp.status, elapsed_ms
            except (http.client.HTTPException, OSError):
                # Reconectar si el servidor cerró el socket keep-alive
                self.conn.close()
                self.conn = http.client.HTTPConnection(
                    self.host, self.port, timeout=self.timeout
                )
                if attempt == 1:
                    raise

        return 0, 0.0

    def close(self) -> None:
        self.conn.close()


def run_benchmark(
    host: str,
    port: int,
    warmup_count: int,
    samples_per_endpoint: int,
    max_p99_ms: float,
) -> int:
    print("=" * 70)
    print("  DCIC-Flix26: Medición de Latencia del Motor de Recomendaciones (E5)")
    print(f"  Destino: http://{host}:{port} | P99 Umbral Máximo: {max_p99_ms:.1f} ms")
    print("=" * 70)

    # 1. Verificar estado del sistema
    status_url = f"http://{host}:{port}/api/status"
    try:
        with urllib.request.urlopen(status_url, timeout=5.0) as resp:
            status_data = json.loads(resp.read().decode("utf-8"))
            if not status_data.get("recommender_ready"):
                print("[ERROR] El recomendador aún no está listo en el sistema:")
                print(f"        {status_data}")
                return 2
    except Exception as e:
        print(f"[ERROR] No se pudo consultar {status_url}: {e}")
        return 2

    # 2. Muestreo de películas y usuarios
    movie_ids, user_ids = sample_catalog_and_users(host, port)
    print(f"[INFO] Películas en muestra: {len(movie_ids)} | Usuarios en muestra: {len(user_ids)}")

    client = PersistentHttpClient(host, port)

    # 3. Fase de calentamiento (Warm-up) descartada de estadísticas
    print(f"\n[WARMUP] Ejecutando {warmup_count} peticiones de calentamiento...")
    for i in range(warmup_count):
        uid = user_ids[i % len(user_ids)]
        mid = movie_ids[i % len(movie_ids)]
        client.get(f"/api/users/{uid}/recommendations?limit=10")
        client.get(f"/api/movies/{mid}/similar?limit=10")
    print("[WARMUP] Calentamiento finalizado. Conexiones y cachés listas.")

    # 4. Medición de recomendaciones por usuario (/api/users/{user_id}/recommendations)
    print(f"\n[BENCHMARK] Midiendo recomendaciones por usuario ({samples_per_endpoint} reqs)...")
    user_latencies: list[float] = []
    user_status_counts: dict[int, int] = {}
    for i in range(samples_per_endpoint):
        uid = user_ids[i % len(user_ids)]
        status_code, lat_ms = client.get(f"/api/users/{uid}/recommendations?limit=10")
        user_latencies.append(lat_ms)
        user_status_counts[status_code] = user_status_counts.get(status_code, 0) + 1

    # 5. Medición de películas similares (/api/movies/{movie_id}/similar)
    print(f"[BENCHMARK] Midiendo películas similares ({samples_per_endpoint} reqs)...")
    movie_latencies: list[float] = []
    movie_status_counts: dict[int, int] = {}
    for i in range(samples_per_endpoint):
        mid = movie_ids[i % len(movie_ids)]
        status_code, lat_ms = client.get(f"/api/movies/{mid}/similar?limit=12")
        movie_latencies.append(lat_ms)
        movie_status_counts[status_code] = movie_status_counts.get(status_code, 0) + 1

    client.close()

    # 6. Procesamiento estadístico
    total_latencies = sorted(user_latencies + movie_latencies)
    user_latencies.sort()
    movie_latencies.sort()

    def stats_for(data: list[float]) -> dict[str, float]:
        return {
            "count": len(data),
            "min": data[0] if data else 0.0,
            "p50": calculate_percentile(data, 50.0),
            "p95": calculate_percentile(data, 95.0),
            "p99": calculate_percentile(data, 99.0),
            "max": data[-1] if data else 0.0,
            "mean": statistics.mean(data) if data else 0.0,
        }

    s_user = stats_for(user_latencies)
    s_movie = stats_for(movie_latencies)
    s_total = stats_for(total_latencies)

    # 7. Reporte en formato Markdown
    print("\n" + "=" * 70)
    print("  RESULTADOS DE RENDIMIENTO Y LATENCIA EXTREMO A EXTREMO (HTTP/1.1 Gateway)")
    print("=" * 70)
    print("\n### Tabla de Percentiles de Latencia (ms)\n")
    print("| Métrica / Endpoint | Muestras | Min (ms) | p50 (ms) | p95 (ms) | p99 | Max (ms) |")
    print("|:-------------------|:--------:|:--------:|:--------:|:--------:|:---:|:--------:|")
    print(
        f"| `/api/users/{{id}}/recommendations` | {int(s_user['count'])} | "
        f"{s_user['min']:.2f} | {s_user['p50']:.2f} | {s_user['p95']:.2f} | "
        f"{s_user['p99']:.2f} | {s_user['max']:.2f} |"
    )
    print(
        f"| `/api/movies/{{id}}/similar` | {int(s_movie['count'])} | "
        f"{s_movie['min']:.2f} | {s_movie['p50']:.2f} | {s_movie['p95']:.2f} | "
        f"{s_movie['p99']:.2f} | {s_movie['max']:.2f} |"
    )
    print(
        f"| **Global (Ambos endpoints)** | **{int(s_total['count'])}** | "
        f"**{s_total['min']:.2f}** | **{s_total['p50']:.2f}** | **{s_total['p95']:.2f}** | "
        f"**{s_total['p99']:.2f}** | **{s_total['max']:.2f}** |"
    )

    print("\nCódigos de respuesta observados:")
    print(f"  - Recomendaciones: {user_status_counts}")
    print(f"  - Similares:       {movie_status_counts}")

    print("\nVerificación de SLA (p99 < 100 ms):")
    p99_val = s_total["p99"]
    if p99_val < max_p99_ms:
        print(f"  [PASS] p99 global = {p99_val:.2f} ms < {max_p99_ms:.1f} ms. Requisito cumplido.")
        return 0
    else:
        print(f"  [FAIL] p99 global = {p99_val:.2f} ms >= {max_p99_ms:.1f} ms. Umbral excedido.")
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Medición de latencia extremo a extremo para el recomendador DCIC-Flix."
    )
    parser.add_argument(
        "--host", default=DEFAULT_HOST, help="Host del gateway (default: localhost)"
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help="Puerto del gateway (default: 8080)"
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=DEFAULT_WARMUP,
        help=f"Cantidad de peticiones de calentamiento (default: {DEFAULT_WARMUP})",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=DEFAULT_SAMPLES_PER_ENDPOINT,
        help=f"Muestras por cada endpoint (default: {DEFAULT_SAMPLES_PER_ENDPOINT})",
    )
    parser.add_argument(
        "--max-p99",
        type=float,
        default=P99_THRESHOLD_MS,
        help=f"Umbral máximo admisible de p99 en ms (default: {P99_THRESHOLD_MS})",
    )

    args = parser.parse_args()
    exit_code = run_benchmark(
        host=args.host,
        port=args.port,
        warmup_count=args.warmup,
        samples_per_endpoint=args.samples,
        max_p99_ms=args.max_p99,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
