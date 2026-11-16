import pytest
from pydantic import ValidationError

from flix_common.contracts.data_reader import (
    OP_COUNT_MOVIES,
    OP_COUNT_REVIEWS,
    OP_GET_AUDIT_DETAILS,
    OP_GET_AUDIT_SUMMARY,
    OP_GET_CURATION_STATE,
    OP_GET_GENRES,
    OP_GET_MOVIE_BY_ID,
    OP_GET_MOVIES,
    OP_GET_MOVIES_BATCH,
    OP_GET_REVIEWS,
    OP_GET_REVIEWS_BATCH,
    OP_GET_REVIEWS_BY_USER,
    OP_GET_USER_BY_ID,
    OP_GET_USERS,
    AuditDetailsParams,
    MovieByIdParams,
    MovieFilter,
    MoviesBatchParams,
    PaginationParams,
    ReviewsByMovieParams,
    ReviewsByUserParams,
    UserByIdParams,
)
from flix_common.contracts.data_writer import (
    OP_DELETE_MOVIES,
    OP_DELETE_REVIEWS,
    OP_SAVE_AUDIT_ENTRIES_BATCH,
    OP_SAVE_AUDIT_ENTRY,
    OP_SET_CURATION_STATE,
    OP_UPDATE_MOVIE_FIELDS,
    OP_UPDATE_REVIEW_FIELDS,
    OP_UPSERT_MOVIE,
    OP_UPSERT_MOVIES_BATCH,
    OP_UPSERT_REVIEW,
    OP_UPSERT_REVIEWS_BATCH,
    DeleteMoviesParams,
    DeleteReviewsParams,
    UpdateMovieFieldsParams,
    UpdateReviewFieldsParams,
)


def test_data_reader_constants():
    assert OP_GET_MOVIES == "get_movies"
    assert OP_GET_MOVIE_BY_ID == "get_movie_by_id"
    assert OP_GET_REVIEWS == "get_reviews"
    assert OP_GET_REVIEWS_BY_USER == "get_reviews_by_user"
    assert OP_GET_USERS == "get_users"
    assert OP_GET_USER_BY_ID == "get_user_by_id"
    assert OP_GET_CURATION_STATE == "get_curation_state"
    assert OP_GET_AUDIT_SUMMARY == "get_audit_summary"
    assert OP_GET_AUDIT_DETAILS == "get_audit_details"
    assert OP_GET_MOVIES_BATCH == "get_movies_batch"
    assert OP_GET_REVIEWS_BATCH == "get_reviews_batch"
    assert OP_COUNT_MOVIES == "count_movies"
    assert OP_COUNT_REVIEWS == "count_reviews"
    assert OP_GET_GENRES == "get_genres"


def test_data_writer_constants():
    assert OP_UPSERT_MOVIE == "upsert_movie"
    assert OP_UPSERT_MOVIES_BATCH == "upsert_movies_batch"
    assert OP_DELETE_MOVIES == "delete_movies"
    assert OP_UPSERT_REVIEW == "upsert_review"
    assert OP_UPSERT_REVIEWS_BATCH == "upsert_reviews_batch"
    assert OP_DELETE_REVIEWS == "delete_reviews"
    assert OP_SET_CURATION_STATE == "set_curation_state"
    assert OP_SAVE_AUDIT_ENTRY == "save_audit_entry"
    assert OP_SAVE_AUDIT_ENTRIES_BATCH == "save_audit_entries_batch"
    assert OP_UPDATE_MOVIE_FIELDS == "update_movie_fields"
    assert OP_UPDATE_REVIEW_FIELDS == "update_review_fields"


def test_pagination_params_defaults():
    p = PaginationParams()
    assert p.page == 1
    assert p.page_size == 50


def test_pagination_params_validation():
    with pytest.raises(ValidationError):
        PaginationParams(page=0)

    with pytest.raises(ValidationError):
        PaginationParams(page_size=0)

    with pytest.raises(ValidationError):
        PaginationParams(page_size=201)

    valid = PaginationParams(page=2, page_size=100)
    assert valid.page == 2
    assert valid.page_size == 100


def test_movie_filter():
    f = MovieFilter(genre="Action", title_search="Matrix", year_min=1999)
    assert f.genre == "Action"
    assert f.title_search == "Matrix"
    assert f.year_min == 1999
    assert f.year_max is None

    empty = MovieFilter()
    assert empty.genre is None


def test_data_reader_param_models():
    m_by_id = MovieByIdParams(movie_id="m123")
    assert m_by_id.movie_id == "m123"

    rev_by_m = ReviewsByMovieParams(movie_id="m123", page=2, page_size=20)
    assert rev_by_m.movie_id == "m123"
    assert rev_by_m.page == 2
    assert rev_by_m.page_size == 20

    rev_by_u = ReviewsByUserParams(user_id="usr_0001")
    assert rev_by_u.user_id == "usr_0001"
    assert rev_by_u.page == 1

    u_by_id = UserByIdParams(user_id="usr_0001")
    assert u_by_id.user_id == "usr_0001"

    batch = MoviesBatchParams(movie_ids=["m1", "m2"])
    assert batch.movie_ids == ["m1", "m2"]

    audit_params = AuditDetailsParams(anomaly_type="corrupt_year", page=1, page_size=25)
    assert audit_params.anomaly_type == "corrupt_year"
    assert audit_params.page_size == 25


def test_data_writer_param_models():
    del_m = DeleteMoviesParams(movie_ids=["m1", "m2"])
    assert del_m.movie_ids == ["m1", "m2"]

    del_r = DeleteReviewsParams(review_ids=["r1"])
    assert del_r.review_ids == ["r1"]

    up_m = UpdateMovieFieldsParams(movie_id="m1", fields={"year": 1994})
    assert up_m.movie_id == "m1"
    assert up_m.fields == {"year": 1994}

    up_r = UpdateReviewFieldsParams(review_id="r1", fields={"rating": 4})
    assert up_r.review_id == "r1"
    assert up_r.fields == {"rating": 4}
