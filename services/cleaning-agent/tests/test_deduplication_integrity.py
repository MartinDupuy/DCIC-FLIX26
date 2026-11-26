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
            "directors": ["Christopher Nolan"],
            "imdb": {"rating": 8.8, "votes": 2000000},
            "genres": ["Action", "Sci-Fi"],
            "poster": "http://img.com/p1.jpg",
        },
        {
            "_id": "m2",
            "title": "  inception  ",
            "year": "2010è",
            "plot": "",
            "directors": ["Christopher Nolan"],
            "imdb": {"rating": 8.8, "votes": 100},
        },
        {
            "_id": "m3",
            "title": "Inception",
            "year": 2010,
            "plot": None,
            "directors": ["Christopher Nolan"],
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


def test_deduplicate_movies_distinct_plots_no_false_positives() -> None:
    """Verifica que películas con mismo título y año pero distinto argumento no se fusionen."""
    # Caso Black Sheep (2006): comedia neocelandesa vs documental
    movies = [
        {
            "_id": "bs_comedy",
            "title": "Black Sheep",
            "year": 2006,
            "plot": "An experiment in genetic engineering turns sheep into killers.",
        },
        {
            "_id": "bs_doc",
            "title": "Black Sheep",
            "year": 2006,
            "plot": "A documentary tracking the struggles of an African-American student.",
        },
    ]

    canonical_map, dup_ids, audits = deduplicate_movies(movies)
    assert canonical_map == {}
    assert dup_ids == []
    assert audits == []


def test_deduplicate_movies_intra_group_duplicates_with_distinct_plots() -> None:
    """Verifica el caso como The Warrior (2001): dos películas distintas del mismo año,

    donde una de ellas tiene una copia duplicada en el dataset.
    """
    movies = [
        # Película A: Guerreros de Koryo (original)
        {
            "_id": "koryo_1",
            "title": "The Warrior",
            "year": 2001,
            "plot": "1375. Nine Koryo warriors sent as envoys to Ming China...",
            "imdb": {"rating": 7.3, "votes": 5000},
        },
        # Película A: Guerreros de Koryo (duplicado)
        {
            "_id": "koryo_2",
            "title": "The Warrior",
            "year": 2001,
            "plot": "1375. Nine Koryo warriors sent as envoys to Ming China...",
            "imdb": {"rating": 7.3, "votes": 10},
        },
        # Película B: India feudal (película totalmente distinta)
        {
            "_id": "india_1",
            "title": "The Warrior",
            "year": 2001,
            "plot": "In feudal India, a warrior who renounces bloodshed is hunted...",
            "imdb": {"rating": 6.9, "votes": 3000},
        },
    ]

    canonical_map, dup_ids, audits = deduplicate_movies(movies)
    # Solo koryo_2 debe ser detectada como duplicada de koryo_1; india_1 debe sobrevivir
    assert dup_ids == ["koryo_2"]
    assert canonical_map == {"koryo_2": "koryo_1"}
    assert len(audits) == 1
    assert audits[0].entity_id == "koryo_2"


def test_deduplicate_movies_unknown_year_not_merged() -> None:
    """Películas con año None o inválido no deben fusionarse ciegamente."""
    movies = [
        {"_id": "u1", "title": "Unknown Journey", "year": None, "plot": "Plot A"},
        {"_id": "u2", "title": "Unknown Journey", "year": None, "plot": "Plot B"},
    ]
    canonical_map, dup_ids, audits = deduplicate_movies(movies)
    assert canonical_map == {}
    assert dup_ids == []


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


def test_deduplicate_movies_without_plot_requires_identity_evidence() -> None:
    movies = [
        {"_id": "np_1", "title": "Mirage", "year": 2010, "directors": ["Director A"]},
        {"_id": "np_2", "title": "Mirage", "year": 2010, "directors": ["Director B"]},
    ]
    canonical_map, dup_ids, _ = deduplicate_movies(movies)
    assert canonical_map == {}
    assert dup_ids == []


def test_deduplicate_single_plot_cluster_with_unplotted_requires_evidence() -> None:
    movies = [
        {
            "_id": "sp_1",
            "title": "Echo",
            "year": 2015,
            "plot": "A detective investigates a cold case in Oslo.",
            "directors": ["Director A"],
        },
        {
            "_id": "sp_2",
            "title": "Echo",
            "year": 2015,
            "directors": ["Director B"],
        },
    ]
    canonical_map, dup_ids, _ = deduplicate_movies(movies)
    assert canonical_map == {}
    assert dup_ids == []


def test_deduplicate_movies_without_plot_merges_with_matching_evidence() -> None:
    movies = [
        {
            "_id": "ev_1",
            "title": "Horizon",
            "year": 2018,
            "directors": ["Director X"],
            "imdb": {"id": "tt12345", "rating": 7.5, "votes": 200},
        },
        {
            "_id": "ev_2",
            "title": "Horizon",
            "year": 2018,
            "imdb": {"id": "tt12345", "rating": 7.5, "votes": 10},
        },
        {
            "_id": "ev_3",
            "title": "Shadow",
            "year": 2019,
            "plot": "Secret agent infiltrates a syndicate.",
            "directors": ["Director Y"],
            "imdb": {"rating": 7.0, "votes": 50},
        },
        {
            "_id": "ev_4",
            "title": "Shadow",
            "year": 2019,
            "directors": ["Director Y"],
        },
    ]
    canonical_map, dup_ids, _ = deduplicate_movies(movies)
    assert set(dup_ids) == {"ev_2", "ev_4"}
    assert canonical_map == {"ev_2": "ev_1", "ev_4": "ev_3"}
