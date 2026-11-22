"""Pruebas unitarias para scripts/measure_cleaning.py."""

from scripts.measure_cleaning import measure_cleaning


def test_measure_cleaning_with_synthetic_data():
    """Valida la agregación correcta de anomalías en el reporte de medición."""
    movies = [
        # 1. Película válida
        {
            "_id": "m1",
            "title": "Good Movie",
            "year": 2020,
            "runtime": 120,
            "genres": ["Action", "Drama"],
            "plot": "A thrilling tale of heroes.",
            "imdb": {"rating": 8.0, "votes": 1000},
        },
        # 2. Película con título sucio, año negativo y runtime string
        {
            "_id": "m2",
            "title": "  Dirty Movie  ",
            "year": -1999,
            "runtime": "95 min",
            "genres": "Comedy, Drama",
            "plot": "Some comedy plot.",
            "imdb": 7.5,
        },
        # 3. Duplicada de m1 con plot idéntico
        {
            "_id": "m3",
            "title": "Good Movie",
            "year": 2020,
            "runtime": 120,
            "genres": ["Action"],
            "plot": "A thrilling tale of heroes.",
            "imdb": {"rating": 7.8, "votes": 500},
        },
        # 4. Duplicada de m1 con plot distinto
        {
            "_id": "m4",
            "title": "Good Movie",
            "year": 2020,
            "runtime": 115,
            "genres": ["Horror"],
            "plot": "A completely different movie about ghosts.",
            "imdb": {"rating": 6.0, "votes": 200},
        },
    ]

    reviews = [
        # 1. Reseña válida
        {
            "_id": "r1",
            "movie_id": "m1",
            "rating": 5,
            "date": "2023-01-15T12:00:00Z",
            "comment": "Outstanding film, deeply moving.",
        },
        # 2. Reseña con fecha string 'yesterday'
        {
            "_id": "r2",
            "movie_id": "m1",
            "rating": 4,
            "date": "yesterday",
            "comment": "Nice acting.",
        },
        # 3. Reseña con comentario basura corto 'ok'
        {
            "_id": "r3",
            "movie_id": "m1",
            "rating": 3,
            "date": "2023-02-01T00:00:00Z",
            "comment": "ok",
        },
        # 4. Reseña con basura obvia '...'
        {
            "_id": "r4",
            "movie_id": "m1",
            "rating": None,
            "date": "2023-03-01T00:00:00Z",
            "comment": "...",
        },
    ]

    report = measure_cleaning(movies, reviews)

    # Validaciones sobre películas
    assert report["dataset"]["total_movies"] == 4
    assert report["movies"]["invalid_title"] == 1
    assert report["movies"]["invalid_year"] == 1
    assert report["movies"]["invalid_runtime"] == 1
    assert report["movies"]["unformatted_genres"] == 1

    # Validaciones sobre deduplicación
    assert report["deduplication"]["duplicate_groups_total"] == 1
    assert report["deduplication"]["groups_with_diff_plot"] == 1

    # Validaciones sobre reseñas
    assert report["dataset"]["total_reviews"] == 4
    # Con FIX-L6, 'yesterday' se resuelve mediante unset de date y auditoría
    assert report["reviews"]["unparsed_dates_count"] == 0
    # Con FIX-L5 ampliado, 'ok' ahora es detectado en fase 1 y no queda como undetected
    assert report["reviews"]["undetected_short_trash_count"] == 0
    assert report["reviews"]["trash_phase1_detected"] == 2  # '...' y 'ok'
