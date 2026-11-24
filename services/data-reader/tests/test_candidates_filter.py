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
