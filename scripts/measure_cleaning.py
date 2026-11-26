#!/usr/bin/env python3
"""Script de medición offline y reproducible del proceso de limpieza contra el dataset real.

Ejecuta las reglas de limpieza sobre dataset/movies.json.gz y dataset/reviews.json.gz
sin requerir Docker, emitiendo un reporte cuantitativo exacto de anomalías y casos borde.
Sirve de referencia para evaluar el impacto de los fixes de la Etapa 2 (Rama fix/limpieza-calidad).
"""

import argparse
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# Asegurar importación de las reglas de cleaning-agent y contratos de flix_common
ROOT_DIR = Path(__file__).resolve().parent.parent
CLEANING_AGENT_DIR = ROOT_DIR / "services" / "cleaning-agent"
if str(CLEANING_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(CLEANING_AGENT_DIR))

from rules.deduplication import deduplicate_movies  # noqa: E402
from rules.movies import clean_movie, normalize_title, normalize_year  # noqa: E402
from rules.reviews import (  # noqa: E402
    clean_review_deterministic,
    is_trash_review,
    normalize_review_date,
)

SHORT_TRASH_CANDIDATES = {"1234", "ok", "idk", "nice", "good", "movie"}


def load_dataset_records(file_path: Path) -> list[dict[str, Any]]:
    """Carga documentos JSON línea a línea desde archivo .json o .json.gz."""
    if not file_path.is_file():
        gz_path = file_path.with_name(f"{file_path.name}.gz")
        if gz_path.is_file():
            file_path = gz_path
        else:
            raise FileNotFoundError(
                f"No se encontró archivo de dataset en {file_path} ni {gz_path}"
            )

    records: list[dict[str, Any]] = []
    if file_path.suffix == ".gz":
        with gzip.open(file_path, "rt", encoding="utf-8") as f:
            for line in f:
                line_str = line.strip()
                if line_str:
                    records.append(json.loads(line_str))
    else:
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                line_str = line.strip()
                if line_str:
                    records.append(json.loads(line_str))
    return records


def measure_cleaning(
    movies: list[dict[str, Any]],
    reviews: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ejecuta las reglas determinísticas y de deduplicación sobre colecciones en memoria."""
    # 1. Películas
    movie_anomalies: Counter[str] = Counter()
    for m in movies:
        _, _, audits = clean_movie(m)
        for a in audits:
            movie_anomalies[a.anomaly_type.value] += 1

    # 2. Deduplicación
    groups: dict[tuple[str, int | None], list[dict[str, Any]]] = defaultdict(list)
    for m in movies:
        t, _ = normalize_title(m.get("title"))
        y, _ = normalize_year(m.get("year"))
        groups[(t.lower(), y)].append(m)

    dup_groups = [g for g in groups.values() if len(g) > 1]
    diff_plots_count = 0
    identical_plots_count = 0
    groups_without_any_plot = 0
    groups_mixed_plot = 0
    for g in dup_groups:
        non_empty_plots = {
            str(m.get("plot") or m.get("fullplot") or "").strip().lower()
            for m in g
            if str(m.get("plot") or m.get("fullplot") or "").strip()
        }
        has_empty = any(
            not str(m.get("plot") or m.get("fullplot") or "").strip() for m in g
        )
        if not non_empty_plots:
            groups_without_any_plot += 1
        elif len(non_empty_plots) == 1 and has_empty:
            groups_mixed_plot += 1

        plots = set(str(m.get("plot") or "").strip().lower() for m in g)
        if len(plots) > 1:
            diff_plots_count += 1
        else:
            identical_plots_count += 1

    canonical_map, dup_ids_to_delete, dup_audits = deduplicate_movies(movies)

    # 3. Reseñas
    review_anomalies: Counter[str] = Counter()
    trash_in_phase1 = 0
    for r in reviews:
        clean_fields, unset_fields, audits, is_trash = clean_review_deterministic(r)
        if is_trash:
            trash_in_phase1 += 1
        for a in audits:
            review_anomalies[a.anomaly_type.value] += 1

    # 4. Fechas string no parseables / no resueltas
    unparsed_dates: Counter[str] = Counter()
    for r in reviews:
        d = r.get("date")
        if isinstance(d, str):
            parsed, _ = normalize_review_date(d)
            # Con FIX-L6 'circa YYYY' se normaliza a datetime y
            # 'yesterday' se sanea con unset y auditoría
            if parsed is None and d.strip().lower() != "yesterday":
                unparsed_dates[d.strip().lower()] += 1

    # 5. Comentarios basura no detectados por reglas actuales
    undetected_trash: Counter[str] = Counter()
    for r in reviews:
        c = r.get("comment") or r.get("text")
        if c is not None and not is_trash_review(c):
            c_str = str(c).strip().lower()
            if c_str in SHORT_TRASH_CANDIDATES:
                undetected_trash[c_str] += 1

    return {
        "dataset": {
            "total_movies": len(movies),
            "total_reviews": len(reviews),
        },
        "movies": {
            "anomalies": dict(movie_anomalies),
            "invalid_rating": movie_anomalies.get("invalid_rating", 0),
            "invalid_year": movie_anomalies.get("invalid_year", 0),
            "unformatted_genres": movie_anomalies.get("unformatted_genres", 0),
            "invalid_title": movie_anomalies.get("invalid_title", 0),
            "invalid_runtime": movie_anomalies.get("invalid_runtime", 0),
        },
        "deduplication": {
            "duplicate_groups_total": len(dup_groups),
            "groups_with_diff_plot": diff_plots_count,
            "groups_with_identical_plot": identical_plots_count,
            "groups_without_any_plot": groups_without_any_plot,
            "groups_single_plot_with_unplotted": groups_mixed_plot,
            "duplicate_ids_purged": len(dup_ids_to_delete),
        },
        "reviews": {
            "anomalies": dict(review_anomalies),
            "invalid_rating": review_anomalies.get("invalid_rating", 0),
            "invalid_date": review_anomalies.get("invalid_date", 0),
            "trash_phase1_detected": trash_in_phase1,
            "unparsed_dates_count": sum(unparsed_dates.values()),
            "unparsed_dates_breakdown": dict(unparsed_dates),
            "undetected_short_trash_count": sum(undetected_trash.values()),
            "undetected_short_trash_breakdown": dict(undetected_trash),
        },
    }


def print_report(results: dict[str, Any]) -> None:
    """Imprime un reporte en consola estructurado en tablas Markdown."""
    print("=" * 70)
    print(" DCIC-Flix26: Reporte de Medición de Limpieza de Datos (Offline)")
    print("=" * 70)
    print(f"Total Películas: {results['dataset']['total_movies']:,}")
    print(f"Total Reseñas:   {results['dataset']['total_reviews']:,}")
    print()

    print("### 1. Películas - Anomalías Determinísticas")
    print("| Anomalía           | Cantidad Detectada |")
    print("|--------------------|--------------------|")
    for k, v in sorted(results["movies"]["anomalies"].items()):
        print(f"| {k:<18} | {v:>18,} |")
    print()

    print("### 2. Deduplicación de Películas")
    dedup = results["deduplication"]
    print(f"- Grupos duplicados totales:       {dedup['duplicate_groups_total']}")
    print(f"  * Con 'plot' idéntico:           {dedup['groups_with_identical_plot']}")
    print(f"  * Con 'plot' distinto (riesgo):  {dedup['groups_with_diff_plot']}")
    print(f"- Películas redundantes a purgar:  {dedup['duplicate_ids_purged']}")
    print()

    print("### 3. Reseñas - Anomalías y Fechas")
    rev = results["reviews"]
    print(f"- Reseñas con invalid_rating:      {rev['invalid_rating']:,}")
    print(f"- Reseñas con invalid_date:        {rev['invalid_date']:,}")
    print(f"- Fechas string sin resolver:      {rev['unparsed_dates_count']}")
    for d_val, count in rev["unparsed_dates_breakdown"].items():
        print(f"    * {d_val!r:<20}: {count}")
    print()

    print("### 4. Detección de Basura en Reseñas")
    print(f"- Basura detectada en fase 1:      {rev['trash_phase1_detected']}")
    print(f"- Basura corta no detectada:       {rev['undetected_short_trash_count']}")
    for pattern, count in rev["undetected_short_trash_breakdown"].items():
        print(f"    * {pattern!r:<20}: {count}")
    print("=" * 70)


def main() -> int:
    parser = argparse.ArgumentParser(description="Medición offline de reglas de limpieza")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=ROOT_DIR / "dataset",
        help="Directorio que contiene movies.json[.gz] y reviews.json[.gz]",
    )
    parser.add_argument("--json", action="store_true", help="Salida en formato JSON puro")
    args = parser.parse_args()

    movies_file = args.dataset_dir / "movies.json"
    reviews_file = args.dataset_dir / "reviews.json"

    try:
        movies = load_dataset_records(movies_file)
        reviews = load_dataset_records(reviews_file)
    except FileNotFoundError as e:
        print(f"Error cargando dataset: {e}", file=sys.stderr)
        return 1

    report = measure_cleaning(movies, reviews)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print_report(report)

    return 0


if __name__ == "__main__":
    sys.exit(main())
