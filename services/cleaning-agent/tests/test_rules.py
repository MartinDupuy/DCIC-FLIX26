"""Pruebas unitarias para las reglas determinísticas de saneamiento (Commit 1)."""

from datetime import UTC, datetime

from flix_common.contracts.audit import AnomalyType
from rules.audit_builder import build_audit_entry
from rules.movies import (
    clean_movie,
    normalize_genres,
    normalize_imdb_rating,
    normalize_runtime,
    normalize_title,
    normalize_year,
)
from rules.reviews import (
    clean_review_deterministic,
    is_trash_review,
    normalize_review_date,
    normalize_review_rating,
)


# ---------------------------------------------------------------------------
# 1. Pruebas de reglas de Películas (movies.py)
# ---------------------------------------------------------------------------
def test_normalize_title() -> None:
    # Título limpio sin cambios
    t, anom = normalize_title("Inception")
    assert t == "Inception"
    assert anom is False

    # Espacios múltiples y extremos
    t, anom = normalize_title("   Star    Wars:   Episode IV   ")
    assert t == "Star Wars: Episode IV"
    assert anom is True

    # Tipo no cadena
    t, anom = normalize_title(12345)
    assert t == "12345"
    assert anom is True


def test_normalize_year() -> None:
    # Año válido
    y, anom = normalize_year(1994)
    assert y == 1994
    assert anom is False

    # Año negativo
    y, anom = normalize_year(-1994)
    assert y == 1994
    assert anom is True

    # Año con caracteres corruptos (ej. '2015è')
    y, anom = normalize_year("2015è")
    assert y == 2015
    assert anom is True

    # Rango de años
    y, anom = normalize_year("1999–2000")
    assert y == 1999
    assert anom is True

    # Fuera de rango permitido (1880-2100)
    y, anom = normalize_year(1500)
    assert y is None
    assert anom is True

    y, anom = normalize_year("3050")
    assert y is None
    assert anom is True

    # None
    y, anom = normalize_year(None)
    assert y is None
    assert anom is True


def test_normalize_runtime() -> None:
    # Runtime entero válido
    r, anom = normalize_runtime(120)
    assert r == 120
    assert anom is False

    # Runtime negativo
    r, anom = normalize_runtime(-95)
    assert r == 95
    assert anom is True

    # String con unidad ('120 min', ' 90 mins ')
    r, anom = normalize_runtime("120 min")
    assert r == 120
    assert anom is True

    r, anom = normalize_runtime("  90 mins  ")
    assert r == 90
    assert anom is True

    # None
    r, anom = normalize_runtime(None)
    assert r is None
    assert anom is False

    # Inválido
    r, anom = normalize_runtime("desconocido")
    assert r is None
    assert anom is True


def test_normalize_genres() -> None:
    # Lista limpia ya normalizada
    g, anom = normalize_genres(["Action", "Drama"])
    assert g == ["Action", "Drama"]
    assert anom is False

    # String delimitado por comas
    g, anom = normalize_genres("Action, Drama, Thriller")
    assert g == ["Action", "Drama", "Thriller"]
    assert anom is True

    # Lista con comas internas, espacios y duplicados
    g, anom = normalize_genres(["Action, Drama", "  Comedy  ", "Drama", "Action"])
    assert g == ["Action", "Drama", "Comedy"]
    assert anom is True

    # None
    g, anom = normalize_genres(None)
    assert g == []
    assert anom is True


def test_normalize_imdb_rating() -> None:
    # Float limpio en rango dentro de dict de MongoDB -> no anómalo
    r, anom = normalize_imdb_rating({"rating": 8.5, "votes": 1200})
    assert r == 8.5
    assert anom is False

    # Float directo
    r, anom = normalize_imdb_rating(8.5)
    assert r == 8.5
    assert anom is False

    # String numérico con espacios -> anómalo por tipo
    r, anom = normalize_imdb_rating("  7.2  ")
    assert r == 7.2
    assert anom is True

    # Dict de MongoDB con rating string -> normaliza a float con anomalía
    r, anom = normalize_imdb_rating({"rating": "8.1", "votes": 1500})
    assert r == 8.1
    assert anom is True

    # Escala 0-100 (ej. 70) -> dividida por 10 con anomalía
    r, anom = normalize_imdb_rating({"rating": 70, "votes": 1500})
    assert r == 7.0
    assert anom is True

    # Centinela negativo (-1) -> no recuperable, anómalo
    r, anom = normalize_imdb_rating({"rating": -1, "votes": 1500})
    assert r is None
    assert anom is True

    # Valor anómalo 14.5 -> no recuperable, anómalo
    r, anom = normalize_imdb_rating({"rating": 14.5, "votes": 1500})
    assert r is None
    assert anom is True

    # Fuera de rango (> 100) -> no recuperable, anómalo
    r, anom = normalize_imdb_rating(115.0)
    assert r is None
    assert anom is True

    # Ausente o None -> no anómalo
    r, anom = normalize_imdb_rating(None)
    assert r is None
    assert anom is False

    # Rating vacío en dict -> anómalo, no recuperable
    r, anom = normalize_imdb_rating({"rating": "", "votes": 1500})
    assert r is None
    assert anom is True


def test_clean_movie_integration() -> None:
    raw_movie = {
        "_id": "mov_corrupt_1",
        "title": "  The   Dark Knight  ",
        "year": "2008è",
        "runtime": "-152 min",
        "genres": "Action, Crime, Drama",
        "imdb": {"rating": "9.0", "votes": 2500000},
    }

    fields, unset_fields, audits = clean_movie(raw_movie, run_id="run_test")
    assert fields is not None
    assert unset_fields is None
    assert fields.title == "The Dark Knight"
    assert fields.year == 2008
    assert fields.runtime == 152
    assert fields.genres == ["Action", "Crime", "Drama"]
    assert fields.imdb_rating == 9.0

    # Verificar que se generaron las auditorías correspondientes
    anomaly_types = [a.anomaly_type for a in audits]
    assert AnomalyType.INVALID_TITLE in anomaly_types
    assert AnomalyType.INVALID_YEAR in anomaly_types
    assert AnomalyType.INVALID_RUNTIME in anomaly_types
    assert AnomalyType.UNFORMATTED_GENRES in anomaly_types
    assert AnomalyType.INVALID_RATING in anomaly_types

    # Película ya limpia con subdocumento imdb no debe generar mutaciones ni auditorías
    clean_dict = {
        "_id": "mov_clean",
        "title": "The Dark Knight",
        "year": 2008,
        "runtime": 152,
        "genres": ["Action", "Crime", "Drama"],
        "imdb": {"rating": 9.0, "votes": 2500000},
    }
    clean_fields, clean_unset, clean_audits = clean_movie(clean_dict)
    assert clean_fields is None
    assert clean_unset is None
    assert len(clean_audits) == 0

    # Película con rating centinela genera unset de imdb.rating
    corrupt_rating_dict = {
        "_id": "mov_corrupt_rating",
        "title": "Inception",
        "imdb": {"rating": -1, "votes": 1000, "id": 1375666},
    }
    corrupt_fields, corrupt_unset, corrupt_audits = clean_movie(corrupt_rating_dict)
    assert corrupt_unset == ["imdb.rating"]
    assert any(a.anomaly_type == AnomalyType.INVALID_RATING for a in corrupt_audits)


# ---------------------------------------------------------------------------
# 2. Pruebas de reglas de Reseñas (reviews.py)
# ---------------------------------------------------------------------------
def test_is_trash_review() -> None:
    # Reseñas basura clásicas
    assert is_trash_review(None) is True
    assert is_trash_review("") is True
    assert is_trash_review("   ") is True
    assert is_trash_review("...") is True
    assert is_trash_review("none") is True
    assert is_trash_review("test") is True
    assert is_trash_review("asdf") is True
    assert is_trash_review("??????") is True
    assert is_trash_review("---") is True

    # Comentarios cortos espurios ampliados (FIX-L5)
    assert is_trash_review("ok") is True
    assert is_trash_review("  OK  ") is True
    assert is_trash_review("nice") is True
    assert is_trash_review("good") is True
    assert is_trash_review("idk") is True
    assert is_trash_review("movie") is True
    assert is_trash_review("1234") is True

    # Reseña válida
    assert is_trash_review("Una película excelente de principio a fin.") is False
    assert is_trash_review("Not a good movie at all.") is False


def test_normalize_review_date() -> None:
    # Datetime ya con tzinfo UTC
    dt = datetime(2023, 5, 10, 12, 0, tzinfo=UTC)
    res_dt, anom = normalize_review_date(dt)
    assert res_dt == dt
    assert anom is False

    # Datetime naive
    naive_dt = datetime(2023, 5, 10, 12, 0)
    res_dt, anom = normalize_review_date(naive_dt)
    assert res_dt.tzinfo == UTC
    assert anom is True

    # Cadena ISO con Z
    res_dt, anom = normalize_review_date("2021-08-15T10:20:30Z")
    assert res_dt == datetime(2021, 8, 15, 10, 20, 30, tzinfo=UTC)
    assert anom is True

    # Dict estilo Mongo {'$date': 1629022830000}
    res_dt, anom = normalize_review_date({"$date": 1629022830000})
    assert res_dt is not None
    assert anom is True

    # Inválido
    res_dt, anom = normalize_review_date("fecha corrupta")
    assert res_dt is None
    assert anom is True

    # Fecha relativa 'yesterday' (FIX-L6)
    res_dt, anom = normalize_review_date("yesterday")
    assert res_dt is None
    assert anom is True

    # Fecha aproximada 'circa YYYY' (FIX-L6)
    res_dt, anom = normalize_review_date("circa 2023")
    assert res_dt == datetime(2023, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert anom is True

    # Fechas dd/mm/aaaa vs mm/dd/aaaa (FIX-L7)
    res_dt, anom = normalize_review_date("05/08/2020")
    assert res_dt == datetime(2020, 8, 5, 0, 0, 0, tzinfo=UTC)
    assert anom is True

    res_dt, anom = normalize_review_date("25/08/2020")
    assert res_dt == datetime(2020, 8, 25, 0, 0, 0, tzinfo=UTC)
    assert anom is True


def test_normalize_review_rating() -> None:
    # Entero válido
    r, is_missing, is_invalid = normalize_review_rating(4)
    assert r == 4
    assert is_missing is False
    assert is_invalid is False

    # Entero fuera de rango
    r, is_missing, is_invalid = normalize_review_rating(0)
    assert r is None
    assert is_missing is True
    assert is_invalid is True

    # Flotante convertible
    r, is_missing, is_invalid = normalize_review_rating(4.0)
    assert r == 4
    assert is_missing is False
    assert is_invalid is True

    # Cadena convertible
    r, is_missing, is_invalid = normalize_review_rating("5")
    assert r == 5
    assert is_missing is False
    assert is_invalid is True

    # None / vacío (requiere imputación semántica)
    r, is_missing, is_invalid = normalize_review_rating(None)
    assert r is None
    assert is_missing is True
    assert is_invalid is False


def test_clean_review_deterministic() -> None:
    # 1. Reseña basura detectada (no emite auditoría en fase 1 para evitar duplicación con fase 4)
    trash_doc = {"_id": "rev_trash", "text": "...", "date": "2020-01-01", "rating": 3}
    fields, unset, audits, is_trash = clean_review_deterministic(trash_doc)
    assert is_trash is True
    assert fields is None
    assert unset is None
    assert len(audits) == 0

    # 2. Reseña válida con fecha sin normalizar y rating float
    valid_doc = {
        "_id": "rev_val",
        "text": "Gran guión y dirección.",
        "date": "2022-03-14T08:00:00Z",
        "rating": 4.0,
    }
    fields, unset, audits, is_trash = clean_review_deterministic(valid_doc)
    assert is_trash is False
    assert unset is None
    assert fields is not None
    assert fields.rating == 4
    assert fields.date == datetime(2022, 3, 14, 8, 0, tzinfo=UTC)
    assert len(audits) == 2
    assert audits[0].anomaly_type == AnomalyType.INVALID_DATE
    assert audits[1].anomaly_type == AnomalyType.INVALID_RATING

    # 3. Reseña con fecha 'yesterday' genera unset de date y auditoría
    yest_doc = {
        "_id": "rev_yest",
        "text": "Comentario perfectamente válido.",
        "date": "yesterday",
        "rating": 5,
    }
    yest_fields, yest_unset, yest_audits, yest_trash = clean_review_deterministic(yest_doc)
    assert yest_trash is False
    assert yest_fields is None
    assert yest_unset == ["date"]
    assert len(yest_audits) == 1
    assert yest_audits[0].anomaly_type == AnomalyType.INVALID_DATE


def test_audit_builder() -> None:
    entry = build_audit_entry(
        entity_type="movie",
        entity_id="mov_10",
        anomaly_type=AnomalyType.INVALID_YEAR,
        description="Año ajustado",
        before={"year": "1994"},
        after={"year": 1994},
    )
    assert entry.entity_type == "movie"
    assert entry.entity_id == "mov_10"
    assert entry.anomaly_type == AnomalyType.INVALID_YEAR
    assert entry.before == {"year": "1994"}
    assert entry.after == {"year": 1994}
