import auth
import pytest
from bson import ObjectId
from cursor import decode_cursor, encode_cursor
from fastapi.testclient import TestClient
from main import app, get_cached_genres, invalidate_genres_cache

client = TestClient(app)

MOCK_TOKENS = {
    "catalog": "cat_secret",
    "cleaning_agent": "clean_secret",
    "recommender": "rec_secret",
    "user_service": "usr_secret",
}


@pytest.fixture(autouse=True)
def setup_tokens(monkeypatch):
    monkeypatch.setattr(auth, "load_service_tokens", lambda: MOCK_TOKENS)


def test_cursor_encoding_and_decoding():
    oid = ObjectId()
    doc_oid = {"_id": oid, "title": "Test"}
    encoded = encode_cursor(doc_oid)
    decoded = decode_cursor(encoded)
    assert decoded == oid

    doc_str = {"_id": "str_12345", "title": "Test"}
    encoded_str = encode_cursor(doc_str)
    decoded_str = decode_cursor(encoded_str)
    assert decoded_str == "str_12345"


def test_cursor_invalid_returns_400():
    headers = {"Authorization": "Bearer cat_secret"}
    resp = client.get("/movies?after=not_a_valid_base64!!!", headers=headers)
    assert resp.status_code == 400
    assert "Cursor de paginación inválido" in resp.json()["detail"]


def test_get_movie_by_id_not_found(monkeypatch):
    # Mock find_one para retornar None
    class FakeCol:
        def find_one(self, query):
            return None

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_secret"}
    resp = client.get("/movies/nonexistent_id", headers=headers)
    assert resp.status_code == 404


def test_get_movie_by_id_success(monkeypatch):
    oid = ObjectId()
    mock_movie = {
        "_id": oid,
        "title": "Inception",
        "year": "2010",
        "genres": ["Action", "Sci-Fi"],
        "imdb": {"rating": 8.8},
        "plot": "Dreams within dreams",
    }

    class FakeCol:
        def find_one(self, query):
            return mock_movie.copy()

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_secret"}
    resp = client.get(f"/movies/{oid}", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == str(oid)
    assert data["title"] == "Inception"
    assert data["imdb_rating"] == 8.8


def test_movies_batch_preserves_raw_data_for_agent(monkeypatch):
    # El lote para cleaning_agent NO debe filtrar campos crudos ni omitir registros
    oid1 = ObjectId()
    oid2 = ObjectId()
    mock_docs = [
        {"_id": oid1, "title": "Dirty Movie", "year": "1959è", "runtime": "110 min"},
        {"_id": oid2, "title": "Negative Runtime", "runtime": -50},
    ]

    class FakeCol:
        def find(self, query):
            return [d.copy() for d in mock_docs]

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer clean_secret"}
    resp = client.post(
        "/movies/batch",
        headers=headers,
        json={"movie_ids": [str(oid1), str(oid2)]},
    )
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 2
    assert items[0]["id"] == str(oid1)
    assert items[0]["year"] == "1959è"
    assert items[1]["runtime"] == -50


def test_genres_endpoint_cleans_dirty_strings(monkeypatch):
    class FakeCol:
        def distinct(self, field):
            return ["Action, Drama", "Sci-Fi / Adventure", "Drama|Music", ["Comedy", "Romance"]]

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    invalidate_genres_cache()

    headers = {"Authorization": "Bearer cat_secret"}
    resp = client.get("/genres", headers=headers)
    assert resp.status_code == 200
    genres = resp.json()
    assert "Action" in genres
    assert "Drama" in genres
    assert "Sci-Fi" in genres
    assert "Adventure" in genres
    assert "Music" in genres
    assert "Comedy" in genres
    assert "Romance" in genres
    assert genres == sorted(genres)


def test_genres_cache_ttl_and_invalidation():
    call_count = {"distinct": 0}

    class FakeCol:
        def distinct(self, field):
            call_count["distinct"] += 1
            if call_count["distinct"] == 1:
                return ["Action", "Drama"]
            return ["Action", "Drama", "Thriller"]

    class FakeDb:
        movies = FakeCol()

    db = FakeDb()
    invalidate_genres_cache()
    current_time = 1000.0

    # 1. Primera llamada: calcula y guarda en caché
    g1 = get_cached_genres(db, time_fn=lambda: current_time)
    assert g1 == ["Action", "Drama"]
    assert call_count["distinct"] == 1

    # 2. Segunda llamada dentro del TTL (40s después): usa caché
    current_time += 40.0
    g2 = get_cached_genres(db, time_fn=lambda: current_time)
    assert g2 == ["Action", "Drama"]
    assert call_count["distinct"] == 1

    # 3. Tercera llamada tras expiración de TTL (total 65s > 60s): recalcula
    current_time += 25.0
    g3 = get_cached_genres(db, time_fn=lambda: current_time)
    assert g3 == ["Action", "Drama", "Thriller"]
    assert call_count["distinct"] == 2

    # 4. Invalidación manual: fuerza recalcular de inmediato
    invalidate_genres_cache()
    g4 = get_cached_genres(db, time_fn=lambda: current_time)
    assert g4 == ["Action", "Drama", "Thriller"]
    assert call_count["distinct"] == 3


def test_offset_pagination_sort_keys_movies(monkeypatch):
    captured_sort = None

    class FakeCol:
        def count_documents(self, query):
            return 0

        def aggregate(self, pipeline):
            nonlocal captured_sort
            for stage in pipeline:
                if "$sort" in stage:
                    captured_sort = stage["$sort"]
            return []

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_secret"}
    resp = client.get("/movies?page=1&page_size=20", headers=headers)
    assert resp.status_code == 200
    assert captured_sort == {"_has_poster": -1, "year": -1, "_id": 1}


def test_offset_pagination_sort_keys_reviews_by_movie(monkeypatch):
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

        def find(self, query):
            return FakeCursor()

    class FakeDb:
        reviews = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_secret"}
    resp = client.get(
        "/movies/mov_123/reviews?page=1&page_size=10&sort_by=rating&sort_dir=asc", headers=headers
    )
    assert resp.status_code == 200
    assert captured_sort == [("rating", 1), ("_id", 1)]


def test_offset_pagination_sort_keys_reviews_by_user(monkeypatch):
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

        def find(self, query):
            return FakeCursor()

    class FakeDb:
        reviews = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer usr_secret"}
    resp = client.get("/users/usr_456/reviews?page=1&page_size=10", headers=headers)
    assert resp.status_code == 200
    assert captured_sort == [("date", -1), ("_id", 1)]


def test_offset_pagination_no_duplicates_across_pages(monkeypatch):
    docs = [
        {"_id": "m1", "title": "Movie 1", "year": 2020},
        {"_id": "m2", "title": "Movie 2", "year": 2020},
        {"_id": "m3", "title": "Movie 3", "year": 2020},
        {"_id": "m4", "title": "Movie 4", "year": 2020},
    ]

    class SimulatedCursor:
        def __init__(self, data):
            self.data = list(data)

        def sort(self, sort_keys):
            # sort_keys is [("year", -1), ("_id", 1)]
            self.data.sort(key=lambda d: (-d.get("year", 0), d.get("_id")))
            return self

        def skip(self, n):
            self.data = self.data[n:]
            return self

        def limit(self, n):
            self.data = self.data[:n]
            return self.data

    class FakeCol:
        def count_documents(self, query):
            return len(docs)

        def aggregate(self, pipeline):
            data = [d.copy() for d in docs]
            skip_n = 0
            limit_n = len(data)
            for stage in pipeline:
                if "$sort" in stage:
                    data.sort(
                        key=lambda d: (
                            -(1 if d.get("poster") else 0),
                            -d.get("year", 0),
                            d.get("_id"),
                        )
                    )
                elif "$skip" in stage:
                    skip_n = stage["$skip"]
                elif "$limit" in stage:
                    limit_n = stage["$limit"]
            return data[skip_n : skip_n + limit_n]

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_secret"}

    resp1 = client.get("/movies?page=1&page_size=2", headers=headers)
    assert resp1.status_code == 200
    page1_ids = [m["id"] for m in resp1.json()["items"]]

    resp2 = client.get("/movies?page=2&page_size=2", headers=headers)
    assert resp2.status_code == 200
    page2_ids = [m["id"] for m in resp2.json()["items"]]

    # No hay duplicados entre páginas y todos los elementos se cubren
    assert len(page1_ids) == 2
    assert len(page2_ids) == 2
    assert set(page1_ids).isdisjoint(set(page2_ids))
    assert set(page1_ids + page2_ids) == {"m1", "m2", "m3", "m4"}
