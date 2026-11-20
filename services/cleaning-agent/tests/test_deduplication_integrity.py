"""Pruebas unitarias para deduplicación de películas e integridad referencial (Commit 2)."""

from flix_common.contracts.audit import AnomalyType
from rules.deduplication import deduplicate_movies
from rules.integrity import find_orphan_reviews, resolve_vote_collisions


def test_deduplicate_movies_no_duplicates() -> None:
    movies = [
        {"_id": "m1", "title": "The Matrix", "year": 1999, "plot": "Sci-fi"},
        {"_id": "m2", "title": "Inception", "year": 2010, "plot": "Dreams"},
        {"_id": "m3", "title": "Interstellar", "year": 2014, "plot": "Space"},
    ]

    canonical_map, dup_ids, audits = deduplicate_movies(movies)
    assert canonical_map == {}
    assert dup_ids == []
    assert audits == []


def test_deduplicate_movies_with_duplicates() -> None:
    # m1 es canónica (tiene plot e IMDb), m2 y m3 son duplicadas de Inception 2010
    movies = [
        {
            "_id": "m1",
            "title": "Inception",
            "year": 2010,
            "plot": "A thief who steals corporate secrets...",
            "imdb": {"rating": 8.8, "votes": 2000000},
            "genres": ["Action", "Sci-Fi"],
            "poster": "http://img.com/p1.jpg",
        },
        {
            "_id": "m2",
            "title": "  inception  ",
            "year": "2010è",
            "plot": "",
            "imdb": {"rating": 8.8, "votes": 100},
        },
        {
            "_id": "m3",
            "title": "Inception",
            "year": 2010,
            "plot": None,
        },
        {
            "_id": "m4",
            "title": "Avatar",
            "year": 2009,
            "plot": "Pandora",
        },
    ]

    canonical_map, dup_ids, audits = deduplicate_movies(movies, run_id="run_dedup")
    assert len(dup_ids) == 2
    assert "m2" in dup_ids
    assert "m3" in dup_ids
    assert canonical_map["m2"] == "m1"
    assert canonical_map["m3"] == "m1"

    assert len(audits) == 2
    for a in audits:
        assert a.anomaly_type == AnomalyType.DUPLICATE_MOVIE
        assert a.entity_type == "movie"
        assert a.after == {"canonical_id": "m1"}


def test_find_orphan_reviews() -> None:
    valid_movie_ids = {"mov_1", "mov_2"}
    reviews = [
        {"_id": "r1", "movie_id": "mov_1", "text": "Buena peli"},
        {"_id": "r2", "movie_id": "mov_999", "text": "Peli inexistente"},
        {"_id": "r3", "movie_id": "mov_2", "text": "Excelente"},
        {"_id": "r4", "movie_id": "mov_888", "text": "Otra inexistente"},
    ]

    surviving, orphan_ids, audits = find_orphan_reviews(reviews, valid_movie_ids)
    assert len(surviving) == 2
    assert [r["_id"] for r in surviving] == ["r1", "r3"]

    assert len(orphan_ids) == 2
    assert orphan_ids == ["r2", "r4"]

    assert len(audits) == 2
    for a in audits:
        assert a.anomaly_type == AnomalyType.ORPHAN_REVIEW
        assert a.entity_type == "review"


def test_resolve_vote_collisions() -> None:
    # u1 tiene 3 votos para m1 en distintas fechas; u2 tiene 1 solo voto
    reviews = [
        {
            "_id": "rev_old",
            "user_id": "u1",
            "movie_id": "m1",
            "date": "2019-01-01T10:00:00Z",
            "rating": 3,
            "text": "Opinión inicial tibia",
        },
        {
            "_id": "rev_latest",
            "user_id": "u1",
            "movie_id": "m1",
            "date": "2022-05-15T18:30:00Z",
            "rating": 5,
            "text": "La volví a ver y es una obra maestra absoluta",
        },
        {
            "_id": "rev_mid",
            "user_id": "u1",
            "movie_id": "m1",
            "date": "2020-08-20T12:00:00Z",
            "rating": 4,
            "text": "Mejoró un poco",
        },
        {
            "_id": "rev_u2",
            "user_id": "u2",
            "movie_id": "m1",
            "date": "2021-03-01T10:00:00Z",
            "rating": 4,
            "text": "Buen film",
        },
    ]

    surviving, dup_ids, audits = resolve_vote_collisions(reviews, run_id="run_coll")

    # Deben sobrevivir rev_latest (el más reciente de u1) y rev_u2 (el único de u2)
    assert len(surviving) == 2
    surviving_ids = [r["_id"] for r in surviving]
    assert "rev_latest" in surviving_ids
    assert "rev_u2" in surviving_ids

    # Deben ser marcados como duplicados rev_old y rev_mid
    assert len(dup_ids) == 2
    assert "rev_old" in dup_ids
    assert "rev_mid" in dup_ids

    # Auditorías generadas
    assert len(audits) == 2
    for a in audits:
        assert a.anomaly_type == AnomalyType.DUPLICATE_REVIEW
        assert a.entity_type == "review"
        assert a.after == {"canonical_review_id": "rev_latest"}
