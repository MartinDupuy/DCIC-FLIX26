from flix_common.contracts.data_reader import MovieFilter
from main import _build_movies_query, get_movies


def test_build_movies_query_all_filters():
    f = MovieFilter(
        genre="Sci-Fi",
        title_search="Matrix",
        year_min=1990,
        year_max=1999,
        min_rating=7.5,
    )
    query = _build_movies_query(f)
    assert query["$or"] == [
        {"genres": "Sci-Fi"},
        {"genres": {"$regex": "Sci\\-Fi", "$options": "i"}},
    ]
    assert query["title"] == {"$regex": "^Matrix", "$options": "i"}
    assert query["year"] == {"$gte": 1990, "$lte": 1999}
    assert query["imdb.rating"] == {"$gte": 7.5}


def test_movies_sort_by_imdb_rating(monkeypatch):
    captured_sort = None

    class FakeCursor:
        def sort(self, sort_keys):
            nonlocal captured_sort
            captured_sort = sort_keys
            return self

        def skip(self, n):
            return self

        def limit(self, n):
            return []

    class FakeCol:
        def count_documents(self, query):
            return 0

        def find(self, query, projection=None):
            return FakeCursor()

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    res = get_movies(
        page=1,
        page_size=10,
        sort_by="imdb_rating",
        min_rating=8.0,
        caller="catalog",
    )
    assert captured_sort == [("imdb.rating", -1), ("imdb.votes", -1), ("_id", 1)]
    assert res.total == 0


def test_movies_sort_by_popularity(monkeypatch):
    captured_sort = None

    class FakeCursor:
        def sort(self, sort_keys):
            nonlocal captured_sort
            captured_sort = sort_keys
            return self

        def skip(self, n):
            return self

        def limit(self, n):
            return []

    class FakeCol:
        def count_documents(self, query):
            return 0

        def find(self, query, projection=None):
            return FakeCursor()

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    res = get_movies(
        page=1,
        page_size=10,
        sort_by="popularity",
        caller="catalog",
    )
    assert captured_sort == [("imdb.votes", -1), ("imdb.rating", -1), ("_id", 1)]
    assert res.total == 0


def test_build_movies_query_media_type():
    q_none = _build_movies_query(MovieFilter())
    assert "type" not in q_none

    q_series = _build_movies_query(MovieFilter(media_type="series"))
    assert q_series["type"] == "series"

    q_movie = _build_movies_query(MovieFilter(media_type="movie", genre="Comedy"))
    assert q_movie["type"] == "movie"
    assert "$or" in q_movie


def test_get_movies_media_type_filter(monkeypatch):
    captured_query = None

    class FakeCursor:
        def sort(self, sort_keys):
            return self

        def skip(self, n):
            return self

        def limit(self, n):
            return []

    class FakeCol:
        def count_documents(self, query):
            nonlocal captured_query
            captured_query = query
            return 0

        def find(self, query, projection=None):
            return FakeCursor()

        def aggregate(self, pipeline):
            return []

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    res = get_movies(
        page=1,
        page_size=10,
        media_type="series",
        caller="catalog",
    )
    assert captured_query == {"type": "series"}
    assert res.total == 0


def test_get_movies_media_type_validation_error(monkeypatch):
    import auth
    from fastapi.testclient import TestClient
    from main import app

    monkeypatch.setattr(
        auth, "load_service_tokens", lambda: {"catalog": "cat_token"}
    )
    tc = TestClient(app)
    resp = tc.get(
        "/movies?media_type=documentary",
        headers={"Authorization": "Bearer cat_token"},
    )
    assert resp.status_code == 422


def test_get_movies_prioritizes_poster_when_default_sort(monkeypatch):
    captured_pipeline = None

    class FakeCol:
        def count_documents(self, query):
            return 0

        def aggregate(self, pipeline):
            nonlocal captured_pipeline
            captured_pipeline = pipeline
            return []

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    res = get_movies(
        page=1,
        page_size=24,
        caller="catalog",
    )
    assert res.total == 0
    assert captured_pipeline is not None
    stages = [list(s.keys())[0] for s in captured_pipeline]
    assert stages == ["$match", "$addFields", "$sort", "$skip", "$limit", "$project"]
    assert captured_pipeline[2]["$sort"] == {"_has_poster": -1, "year": -1, "_id": 1}


def test_get_movies_title_search_skips_poster_pipeline(monkeypatch):
    find_called = False

    class FakeCursor:
        def sort(self, sort_keys):
            return self

        def skip(self, n):
            return self

        def limit(self, n):
            return []

    class FakeCol:
        def count_documents(self, query):
            return 0

        def find(self, query, projection=None):
            nonlocal find_called
            find_called = True
            return FakeCursor()

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    get_movies(
        page=1,
        page_size=24,
        title_search="Matrix",
        caller="catalog",
    )
    assert find_called is True


