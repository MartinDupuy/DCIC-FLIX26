import pytest
from flix_common.client import DataReaderClient
from flix_common.contracts.data_reader import (
    MAX_BATCH_SIZE,
    ROUTE_COUNT_MOVIES,
    ROUTE_COUNT_REVIEWS,
    ROUTE_MOVIE_BY_ID,
    ROUTE_MOVIES,
    ROUTE_MOVIES_BATCH,
    ROUTE_REVIEWS,
    ROUTE_REVIEWS_BATCH,
    ROUTE_REVIEWS_BY_MOVIE,
    ROUTE_REVIEWS_BY_USER,
    ROUTE_USER_BY_ID,
    CursorPage,
    MovieFilter,
    MovieSummary,
    OffsetPage,
    ReviewItem,
)
from flix_common.contracts.data_writer import (
    ROUTE_AUDIT,
    ROUTE_AUDIT_BATCH,
    ROUTE_DELETE_ENTITIES,
    ROUTE_MOVIES_BULK_UPDATE,
    ROUTE_REVIEWS_BULK_UPDATE,
    ROUTE_REVIEWS_UPDATE_BY_FILTER,
    BulkUpdateMovieItem,
    BulkUpdateMoviesParams,
    BulkUpdateReviewItem,
    DeleteEntitiesParams,
    MovieRepointMapping,
    MovieUpdateFields,
    RepointReviewsParams,
    ReviewUpdateFields,
)
from flix_common.contracts.data_writer import (
    ROUTE_CURATION_STATE as ROUTE_WRITER_CURATION_STATE,
)
from pydantic import ValidationError


# ---------------------------------------------------------------------------
# Tests de Rutas
# ---------------------------------------------------------------------------
def test_static_routes_precede_path_param_routes():
    assert ROUTE_MOVIES_BATCH.startswith(ROUTE_MOVIES)
    assert ROUTE_COUNT_MOVIES.startswith(ROUTE_MOVIES)
    assert ROUTE_MOVIE_BY_ID == "/movies/{movie_id}"

    assert ROUTE_REVIEWS_BATCH.startswith(ROUTE_REVIEWS)
    assert ROUTE_COUNT_REVIEWS.startswith(ROUTE_REVIEWS)
    assert ROUTE_REVIEWS_BY_MOVIE == "/movies/{movie_id}/reviews"
    assert ROUTE_REVIEWS_BY_USER == "/users/{user_id}/reviews"

    assert ROUTE_USER_BY_ID == "/users/{user_id}"


def test_writer_routes():
    assert ROUTE_DELETE_ENTITIES == "/entities/delete"
    assert ROUTE_MOVIES_BULK_UPDATE == "/movies/bulk-update"
    assert ROUTE_REVIEWS_BULK_UPDATE == "/reviews/bulk-update"
    assert ROUTE_REVIEWS_UPDATE_BY_FILTER == "/reviews/update-by-filter"
    assert ROUTE_WRITER_CURATION_STATE == "/curation-state"
    assert ROUTE_AUDIT == "/audit"
    assert ROUTE_AUDIT_BATCH == "/audit/batch"


# ---------------------------------------------------------------------------
# Tests de Tolerancia a Datos Crudos en Lectura (Asimetría)
# ---------------------------------------------------------------------------
def test_movie_summary_accepts_dirty_data():
    # Acepta year como string '1959è', runtime como '110 min' o negativo
    movie = MovieSummary.model_validate(
        {
            "id": "573a13a4f29313caabd10527",
            "title": "A Fish Tale",
            "year": "1959è",
            "genres": "Drama, Music",
            "runtime": "110 min",
            "imdb_rating": "7.7",
            "extra_field_ignored": "should_not_fail",
        }
    )
    assert movie.id == "573a13a4f29313caabd10527"
    assert movie.year == "1959è"
    assert movie.genres == "Drama, Music"
    assert movie.runtime == "110 min"
    assert movie.imdb_rating == "7.7"


def test_movie_summary_accepts_clean_data():
    movie = MovieSummary.model_validate(
        {
            "id": "573a13a4f29313caabd10527",
            "title": "A Fish Tale",
            "year": 1959,
            "genres": ["Drama", "Music"],
            "runtime": 110,
            "imdb_rating": 7.7,
        }
    )
    assert movie.year == 1959
    assert movie.genres == ["Drama", "Music"]
    assert movie.runtime == 110


def test_review_item_accepts_dirty_data():
    # Acepta rating fuera de rango o como string '999', fecha como string, comment vacio
    rev = ReviewItem.model_validate(
        {
            "id": "rev_01",
            "movie_id": "mov_01",
            "user_id": "usr_0001",
            "rating": "999",
            "comment": "",
            "date": "06/04/2024",
            "unknown_extra": 123,
        }
    )
    assert rev.id == "rev_01"
    assert rev.rating == "999"
    assert rev.comment == ""
    assert rev.date == "06/04/2024"


def test_review_item_accepts_null_rating():
    rev = ReviewItem.model_validate(
        {
            "id": "rev_02",
            "movie_id": "mov_01",
            "user_id": "usr_0001",
            "rating": None,
        }
    )
    assert rev.rating is None


# ---------------------------------------------------------------------------
# Tests de Modelos de Paginación
# ---------------------------------------------------------------------------
def test_offset_page_computed_total_pages():
    page = OffsetPage[str](items=["a", "b"], total=105, page=1, page_size=50)
    assert page.total_pages == 3

    page_exact = OffsetPage[str](items=["a"], total=100, page=1, page_size=50)
    assert page_exact.total_pages == 2

    page_empty = OffsetPage[str](items=[], total=0, page=1, page_size=50)
    assert page_empty.total_pages == 1


def test_cursor_page_opaque():
    page = CursorPage[str](items=["item1", "item2"], next_cursor="eyJpZCI6ICJ4In0=")
    assert page.next_cursor == "eyJpZCI6ICJ4In0="
    assert page.items == ["item1", "item2"]


# ---------------------------------------------------------------------------
# Tests de Mutación Estricta y Cerrada (Escritura)
# ---------------------------------------------------------------------------
def test_movie_update_fields_strict():
    # Rechaza valores sucios
    with pytest.raises(ValidationError):
        MovieUpdateFields(year="1994")  # type: ignore

    with pytest.raises(ValidationError):
        MovieUpdateFields(runtime=-10)

    # Rechaza set completamente vacio
    with pytest.raises(ValidationError):
        MovieUpdateFields()

    # Rechaza campos extra
    with pytest.raises(ValidationError):
        MovieUpdateFields.model_validate({"year": 1994, "unknown": "fail"})

    # Valido
    fields = MovieUpdateFields(year=1994, runtime=120)
    assert fields.year == 1994
    assert fields.runtime == 120


def test_bulk_update_movies_params_validations():
    # Lote valido
    params = BulkUpdateMoviesParams(
        items=[
            BulkUpdateMovieItem(id="m1", set=MovieUpdateFields(year=1990)),
            BulkUpdateMovieItem(id="m2", set=MovieUpdateFields(runtime=90)),
        ]
    )
    assert len(params.items) == 2

    # Rechaza IDs duplicados en el lote
    with pytest.raises(ValidationError, match="No se permiten IDs duplicados"):
        BulkUpdateMoviesParams(
            items=[
                BulkUpdateMovieItem(id="m1", set=MovieUpdateFields(year=1990)),
                BulkUpdateMovieItem(id="m1", set=MovieUpdateFields(runtime=90)),
            ]
        )

    # Rechaza mas de MAX_BATCH_SIZE elementos
    too_many = [
        BulkUpdateMovieItem(id=f"m_{i}", set=MovieUpdateFields(year=2000))
        for i in range(MAX_BATCH_SIZE + 1)
    ]
    with pytest.raises(ValidationError):
        BulkUpdateMoviesParams(items=too_many)


def test_bulk_update_movie_item_unset_whitelist():
    """Valida la lista blanca de campos permitidos para unset en películas."""
    # Válidos: runtime, imdb.rating, imdb
    item = BulkUpdateMovieItem(
        id="m1",
        set=MovieUpdateFields(year=2020),
        unset=["runtime", "imdb.rating"],
    )
    assert item.unset == ["runtime", "imdb.rating"]

    # Inválido: campo no reconocido
    with pytest.raises(ValidationError, match="Campos no permitidos para unset"):
        BulkUpdateMovieItem(
            id="m1",
            set=MovieUpdateFields(year=2020),
            unset=["not_a_valid_field"],
        )


def test_bulk_update_review_item_unset():
    """Valida la lista blanca de campos permitidos para unset en reseñas."""
    # Válido con set y unset
    item = BulkUpdateReviewItem(
        id="r1",
        set=ReviewUpdateFields(rating=4),
        unset=["date"],
    )
    assert item.unset == ["date"]

    # Válido sólo con unset
    item_only_unset = BulkUpdateReviewItem(
        id="r2",
        unset=["date"],
    )
    assert item_only_unset.unset == ["date"]

    # Inválido: campo no permitido en reseñas
    with pytest.raises(ValidationError, match="Campos no permitidos para unset en reseñas"):
        BulkUpdateReviewItem(id="r3", unset=["rating"])

    # Inválido: sin set ni unset
    with pytest.raises(ValidationError, match="Debe especificarse al menos 'set' o 'unset'"):
        BulkUpdateReviewItem(id="r4")


def test_review_update_fields_strict():
    # Rating debe ser entre 1 y 5
    with pytest.raises(ValidationError):
        ReviewUpdateFields(rating=10)

    with pytest.raises(ValidationError):
        ReviewUpdateFields(rating=0)

    # Rechaza set vacio
    with pytest.raises(ValidationError):
        ReviewUpdateFields()

    valid = ReviewUpdateFields(rating=4, comment="Great movie!")
    assert valid.rating == 4


def test_repoint_reviews_params():
    # Rechaza old_movie_id == canonical_movie_id
    with pytest.raises(ValidationError, match="deben ser distintos"):
        MovieRepointMapping(old_movie_id="same_id", canonical_movie_id="same_id")

    valid_mapping = MovieRepointMapping(old_movie_id="old_123", canonical_movie_id="canon_123")
    params = RepointReviewsParams(mappings=[valid_mapping])
    assert len(params.mappings) == 1
    assert params.mappings[0].old_movie_id == "old_123"


def test_delete_entities_params_batch_limit():
    # Valido
    params = DeleteEntitiesParams(entity_type="movie", ids=["id1", "id2"])
    assert params.entity_type == "movie"

    # Rechaza mas de MAX_BATCH_SIZE
    too_many_ids = [f"id_{i}" for i in range(MAX_BATCH_SIZE + 1)]
    with pytest.raises(ValidationError):
        DeleteEntitiesParams(entity_type="movie", ids=too_many_ids)


# ---------------------------------------------------------------------------
# Tests de Cliente y Utilidades
# ---------------------------------------------------------------------------
def test_data_reader_client_instantiation():
    client = DataReaderClient(base_url="http://data-reader:8000", timeout=5.0)
    assert client.base_url == "http://data-reader:8000"
    assert client.timeout == 5.0


def test_movie_filter_media_type():
    f_none = MovieFilter()
    assert f_none.media_type is None
    assert "media_type" not in f_none.model_dump(exclude_none=True)

    f_movie = MovieFilter(media_type="movie")
    assert f_movie.media_type == "movie"
    assert f_movie.model_dump(exclude_none=True)["media_type"] == "movie"

    f_series = MovieFilter(media_type="series")
    assert f_series.media_type == "series"
    assert f_series.model_dump(exclude_none=True)["media_type"] == "series"

    with pytest.raises(ValidationError):
        MovieFilter(media_type="documentary")


def test_review_item_interaction_id_optional():
    from flix_common.contracts.data_reader import ReviewItem

    without_id = ReviewItem(id="r1", movie_id="m1", user_id="u1", rating=4)
    assert without_id.interaction_id is None

    with_id = ReviewItem(
        id="r2",
        movie_id="m1",
        user_id="u1",
        rating=5,
        interaction_id="00000000-0000-4000-8000-000000000001",
    )
    assert with_id.interaction_id == "00000000-0000-4000-8000-000000000001"

