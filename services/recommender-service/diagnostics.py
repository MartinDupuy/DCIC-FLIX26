"""Módulo de diagnóstico estadístico de densidad y distribución del dataset.

Calcula métricas estructurales de la matriz de utilidad usuario-película:
- Cantidad de usuarios, películas e interacciones.
- Densidad global de la matriz usuario-película.
- Cuantiles de reseñas por usuario y por película.
- Distribución de calificaciones (histograma y media).
- Proporción de calificaciones originales vs imputadas.
- Cobertura del catálogo y porcentaje de películas frías (sin reseñas).
"""

import gzip
import json
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from domain import Movie, Review


def _calculate_quantiles(data: list[int | float]) -> dict[str, float]:
    """Calcula mínimo, p25, mediana, p75, máximo y media sobre una serie numérica."""
    if not data:
        return {
            "min": 0.0,
            "p25": 0.0,
            "median": 0.0,
            "p75": 0.0,
            "max": 0.0,
            "mean": 0.0,
        }
    sorted_d = sorted(data)
    n = len(sorted_d)
    mean_val = float(statistics.mean(sorted_d))
    median_val = float(statistics.median(sorted_d))

    if n == 1:
        val = float(sorted_d[0])
        return {
            "min": val,
            "p25": val,
            "median": val,
            "p75": val,
            "max": val,
            "mean": val,
        }

    # Percentiles estándar
    def get_pct(p: float) -> float:
        k = (n - 1) * p
        f = int(k)
        c = f + 1
        if c >= n:
            return float(sorted_d[-1])
        d = k - f
        return float(sorted_d[f] + d * (sorted_d[c] - sorted_d[f]))

    return {
        "min": float(sorted_d[0]),
        "p25": get_pct(0.25),
        "median": median_val,
        "p75": get_pct(0.75),
        "max": float(sorted_d[-1]),
        "mean": mean_val,
    }


def compute_dataset_diagnostics(
    movies: list[Movie],
    reviews: list[Review],
) -> dict[str, Any]:
    """Computa el diagnóstico cuantitativo exacto sobre listas de películas y reseñas."""
    total_movies = len(movies)
    total_reviews = len(reviews)

    # Identificadores únicos
    catalog_movie_ids = {m.id for m in movies}
    reviews_by_user: Counter[str] = Counter()
    reviews_by_movie: Counter[str] = Counter()
    ratings_counter: Counter[float] = Counter()

    imputed_count = 0
    imputed_ratings: list[float] = []
    original_ratings: list[float] = []

    for r in reviews:
        reviews_by_user[r.user_id] += 1
        reviews_by_movie[r.movie_id] += 1
        ratings_counter[round(r.rating, 1)] += 1

        if r.is_imputed:
            imputed_count += 1
            imputed_ratings.append(r.rating)
        else:
            original_ratings.append(r.rating)

    unique_users = len(reviews_by_user)
    movies_with_reviews = len(reviews_by_movie)
    movies_in_catalog_with_reviews = len(catalog_movie_ids & set(reviews_by_movie.keys()))
    movies_without_reviews = max(0, total_movies - movies_in_catalog_with_reviews)

    # Densidad de la matriz de utilidad (R / (|U| * |M|))
    possible_cells = unique_users * total_movies
    density = (total_reviews / possible_cells) if possible_cells > 0 else 0.0

    user_counts = list(reviews_by_user.values())
    movie_counts_active = list(reviews_by_movie.values())
    # Para la distribución completa de películas en el catálogo (incluyendo las de 0 reseñas)
    all_movie_counts = [reviews_by_movie.get(m.id, 0) for m in movies]

    pct_movies_without_reviews = (
        (movies_without_reviews / total_movies * 100.0) if total_movies > 0 else 0.0
    )
    pct_imputed = (imputed_count / total_reviews * 100.0) if total_reviews > 0 else 0.0

    return {
        "total_movies": total_movies,
        "total_reviews": total_reviews,
        "total_users": unique_users,
        "movies_with_reviews": movies_with_reviews,
        "movies_in_catalog_with_reviews": movies_in_catalog_with_reviews,
        "movies_without_reviews": movies_without_reviews,
        "pct_movies_without_reviews": pct_movies_without_reviews,
        "matrix_density": density,
        "matrix_density_pct": density * 100.0,
        "reviews_per_user_quantiles": _calculate_quantiles(user_counts),
        "reviews_per_active_movie_quantiles": _calculate_quantiles(movie_counts_active),
        "reviews_per_catalog_movie_quantiles": _calculate_quantiles(all_movie_counts),
        "imputed_reviews_count": imputed_count,
        "original_reviews_count": total_reviews - imputed_count,
        "pct_imputed_reviews": pct_imputed,
        "mean_original_rating": (
            float(statistics.mean(original_ratings)) if original_ratings else 0.0
        ),
        "mean_imputed_rating": (
            float(statistics.mean(imputed_ratings)) if imputed_ratings else 0.0
        ),
        "mean_global_rating": (
            float(statistics.mean(original_ratings + imputed_ratings))
            if (original_ratings or imputed_ratings)
            else 0.0
        ),
        "ratings_distribution": dict(sorted(ratings_counter.items())),
    }


def format_diagnostics_report(diag: dict[str, Any]) -> str:
    """Genera un reporte Markdown detallado a partir del diccionario de diagnósticos."""
    u_q = diag["reviews_per_user_quantiles"]
    m_act_q = diag["reviews_per_active_movie_quantiles"]
    m_cat_q = diag["reviews_per_catalog_movie_quantiles"]

    lines = [
        "# Informe de Diagnóstico: Densidad y Distribución del Dataset (E5b)",
        "",
        "## 1. Dimensiones de la Matriz de Utilidad",
        f"- **Usuarios con reseñas (|U|):** {diag['total_users']:,}",
        f"- **Películas en catálogo (|M|):** {diag['total_movies']:,}",
        f"- **Películas del catálogo con reseñas:** {diag['movies_in_catalog_with_reviews']:,}",
        (
            f"- **Películas sin reseñas (catálogo frío):** "
            f"{diag['movies_without_reviews']:,} ({diag['pct_movies_without_reviews']:.2f}%)"
        ),
        f"- **Total de interacciones / reseñas (R):** {diag['total_reviews']:,}",
        (
            f"- **Densidad de la matriz de utilidad:** "
            f"{diag['matrix_density']:.6f} ({diag['matrix_density_pct']:.4f}%)"
        ),
        f"- **Esparcimiento (Sparsity):** {100.0 - diag['matrix_density_pct']:.4f}%",
        "",
        "## 2. Cuantiles de Actividad e Interacciones",
        "",
        "| Entidad | Min | p25 | Mediana (p50) | p75 | Max | Media |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        (
            f"| **Reseñas por Usuario** | {u_q['min']:.0f} | {u_q['p25']:.1f} | "
            f"{u_q['median']:.1f} | {u_q['p75']:.1f} | {u_q['max']:.0f} | {u_q['mean']:.2f} |"
        ),
        (
            f"| **Reseñas por Película Activa** | {m_act_q['min']:.0f} | {m_act_q['p25']:.1f} | "
            f"{m_act_q['median']:.1f} | {m_act_q['p75']:.1f} | {m_act_q['max']:.0f} | "
            f"{m_act_q['mean']:.2f} |"
        ),
        (
            f"| **Reseñas por Película de Catálogo** | {m_cat_q['min']:.0f} | "
            f"{m_cat_q['p25']:.1f} | {m_cat_q['median']:.1f} | {m_cat_q['p75']:.1f} | "
            f"{m_cat_q['max']:.0f} | {m_cat_q['mean']:.2f} |"
        ),
        "",
        "## 3. Procedencia de las Calificaciones (Decisión N1)",
        (
            f"- **Ratings Originales:** {diag['original_reviews_count']:,} "
            f"({100.0 - diag['pct_imputed_reviews']:.2f}%) | "
            f"Media: {diag['mean_original_rating']:.2f}"
        ),
        (
            f"- **Ratings Imputados:** {diag['imputed_reviews_count']:,} "
            f"({diag['pct_imputed_reviews']:.2f}%) | "
            f"Media: {diag['mean_imputed_rating']:.2f}"
        ),
        f"- **Media Global:** {diag['mean_global_rating']:.2f}",
        "",
        "## 4. Distribución de Calificaciones",
        "",
        "| Calificación | Frecuencia | Porcentaje |",
        "| :---: | :---: | :---: |",
    ]

    total_r = diag["total_reviews"]
    for rating, count in diag["ratings_distribution"].items():
        pct = (count / total_r * 100.0) if total_r > 0 else 0.0
        lines.append(f"| {rating:.1f} | {count:,} | {pct:.2f}% |")

    return "\n".join(lines)


def _mean_genre_concentration(
    user_movie_pairs: list[tuple[str, str]],
    movie_genres: dict[str, list[str]],
) -> tuple[float, int]:
    by_user: dict[str, list[str]] = defaultdict(list)
    for uid, mid in user_movie_pairs:
        if mid in movie_genres:
            by_user[uid].append(mid)

    concentrations: list[float] = []
    for mids in by_user.values():
        if len(mids) < 2:
            continue
        counts: Counter[str] = Counter()
        for mid in mids:
            for g in movie_genres[mid]:
                counts[g] += 1
        total = sum(counts.values())
        if total > 0:
            concentrations.append(sum((c / total) ** 2 for c in counts.values()))

    if not concentrations:
        return 0.0, 0
    return float(statistics.mean(concentrations)), len(concentrations)


def preference_signal_report(
    movies: list[Movie],
    reviews: list[Review],
    permutations: int = 200,
    seed: int = 42,
) -> dict[str, Any]:
    """Evalúa la señal de preferencias de usuarios frente a un modelo nulo permutado.

    Nota de fuente (FIX-Q6): con --offline se ejecuta sobre los archivos crudos
    dataset/movies.json.gz y dataset/reviews.json.gz; en modo conectado utiliza los
    datos curados provistos por data-reader.
    """
    movie_genres = {m.id: list(m.genres) for m in movies if m.genres}
    pairs = [(r.user_id, r.movie_id) for r in reviews if r.movie_id in movie_genres]

    real_conc, users_evaluated = _mean_genre_concentration(pairs, movie_genres)

    rng = random.Random(seed)
    uids = [u for u, _ in pairs]
    mids = [m for _, m in pairs]
    perm_concs: list[float] = []

    if pairs and permutations > 0 and users_evaluated > 0:
        for _ in range(permutations):
            shuffled_mids = list(mids)
            rng.shuffle(shuffled_mids)
            c, _ = _mean_genre_concentration(list(zip(uids, shuffled_mids)), movie_genres)
            perm_concs.append(c)

    perm_mean = float(statistics.mean(perm_concs)) if perm_concs else real_conc
    exceeds = sum(1 for c in perm_concs if c >= real_conc)
    p_value = (exceeds + 1) / (len(perm_concs) + 1) if perm_concs else 1.0

    movie_imdb = {m.id: float(m.imdb_rating) for m in movies if m.imdb_rating is not None}
    rating_pairs = [
        (float(r.rating), movie_imdb[r.movie_id])
        for r in reviews
        if r.rating is not None and r.movie_id in movie_imdb
    ]

    corr = 0.0
    if len(rating_pairs) >= 2:
        xs = [p[0] for p in rating_pairs]
        ys = [p[1] for p in rating_pairs]
        mx = statistics.mean(xs)
        my = statistics.mean(ys)
        num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        den_x = math.sqrt(sum((x - mx) ** 2 for x in xs))
        den_y = math.sqrt(sum((y - my) ** 2 for y in ys))
        if den_x > 0 and den_y > 0:
            corr = num / (den_x * den_y)

    return {
        "users_evaluated": users_evaluated,
        "real_concentration": real_conc,
        "permuted_concentration_mean": perm_mean,
        "p_value": p_value,
        "permutations": permutations,
        "seed": seed,
        "rating_imdb_correlation": corr,
        "rating_pairs_count": len(rating_pairs),
    }


def format_preference_signal_markdown(report: dict[str, Any]) -> str:
    """Formatea el informe de señal de preferencias en Markdown."""
    lines = [
        "## Informe de Señal de Preferencias del Dataset",
        "",
        f"- **Usuarios evaluados (>=2 reseñas con género):** {report['users_evaluated']:,}",
        f"- **Concentración real de géneros:** {report['real_concentration']:.4f}",
        (
            f"- **Concentración permutada ({report['permutations']} perm., "
            f"seed={report['seed']}):** {report['permuted_concentration_mean']:.4f}"
        ),
        f"- **p-valor empírico:** {report['p_value']:.4f}",
        (
            f"- **Correlación rating usuario vs. IMDb ({report['rating_pairs_count']:,} "
            f"pares):** {report['rating_imdb_correlation']:.4f}"
        ),
    ]
    return "\n".join(lines)


def load_dataset_offline() -> tuple[list[Movie], list[Review]]:
    """Carga de contingencia directa desde los archivos comprimidos del dataset."""
    root_dir = Path(__file__).resolve().parent.parent.parent
    movies_gz = root_dir / "dataset" / "movies.json.gz"
    reviews_gz = root_dir / "dataset" / "reviews.json.gz"

    if not movies_gz.is_file() or not reviews_gz.is_file():
        raise FileNotFoundError(
            f"No se encontraron archivos en {movies_gz} o {reviews_gz}."
        )

    movies: list[Movie] = []
    with gzip.open(movies_gz, "rt", encoding="utf-8") as f:
        for line in f:
            line_str = line.strip()
            if line_str:
                movies.append(Movie.from_dict(json.loads(line_str)))

    reviews: list[Review] = []
    with gzip.open(reviews_gz, "rt", encoding="utf-8") as f:
        for line in f:
            line_str = line.strip()
            if line_str:
                reviews.append(Review.from_dict(json.loads(line_str)))

    return movies, reviews


def run_diagnostics(force_offline: bool = False, include_signal: bool = False) -> int:
    """Punto de entrada ejecutable del informe de diagnóstico."""
    print("Iniciando carga de datos para diagnóstico...")
    movies: list[Movie] = []
    reviews: list[Review] = []

    if not force_offline:
        # 1. Intentar carga vía DataLoader (producción / data-reader)
        try:
            from loader import DataLoader

            loader = DataLoader(page_size=500, max_retries=1, retry_delay=0.1)
            movies, reviews = loader.load_all()
            print(
                f"Datos cargados exitosamente vía DataLoader: "
                f"{len(movies)} films, {len(reviews)} revs."
            )
        except Exception as e:
            print(f"[WARN] No se pudo cargar vía data-reader ({e}). Usando dataset local...")
            try:
                movies, reviews = load_dataset_offline()
                print(
                    f"Datos cargados desde dataset local: "
                    f"{len(movies)} films, {len(reviews)} revs."
                )
            except Exception as local_err:
                print(f"[ERROR] Falló la carga offline: {local_err}", file=sys.stderr)
                return 1
    else:
        try:
            movies, reviews = load_dataset_offline()
            print(
                f"Datos cargados desde dataset local: "
                f"{len(movies)} films, {len(reviews)} revs."
            )
        except Exception as local_err:
            print(f"[ERROR] Falló la carga offline: {local_err}", file=sys.stderr)
            return 1

    # 2. Computar métricas y generar reporte
    diag = compute_dataset_diagnostics(movies, reviews)
    report = format_diagnostics_report(diag)
    print("\n" + report)
    if include_signal:
        sig = preference_signal_report(movies, reviews)
        print("\n" + format_preference_signal_markdown(sig))
    return 0


if __name__ == "__main__":
    offline_mode = "--offline" in sys.argv
    signal_mode = "--signal" in sys.argv
    sys.exit(run_diagnostics(force_offline=offline_mode, include_signal=signal_mode))
