import auth
import pytest
from bson import ObjectId
from cursor import decode_cursor, encode_cursor
from fastapi.testclient import TestClient
from main import app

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
    monkeypatch.setattr("main._genres_cache", None)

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
