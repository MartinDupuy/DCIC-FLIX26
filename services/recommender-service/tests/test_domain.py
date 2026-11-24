from domain import Movie, Review


def test_movie_from_dict_complete() -> None:
    data = {
        "id": "573a1390f29313caabcd42e8",
        "title": "The Great Train Robbery",
        "year": "1903",
        "genres": ["Action", "Short", "Western"],
        "directors": ["Edwin S. Porter"],
        "cast": ["A.C. Abadie", "Gilbert M. 'Broncho Billy' Anderson"],
        "plot": "A group of bandits hold up a train.",
        "fullplot": "A group of bandits stage a brazen train hold-up...",
        "poster": "https://example.com/poster.jpg",
        "imdb": {
            "rating": "7.4",
            "votes": "9800",
        },
    }
    movie = Movie.from_dict(data)
    assert movie.id == "573a1390f29313caabcd42e8"
    assert movie.title == "The Great Train Robbery"
    assert movie.year == 1903
    assert movie.genres == ["Action", "Short", "Western"]
    assert movie.directors == ["Edwin S. Porter"]
    assert len(movie.cast) == 2
    assert movie.imdb_rating == 7.4
    assert movie.imdb_votes == 9800
    assert movie.plot == "A group of bandits hold up a train."


def test_movie_from_dict_minimal_and_fallbacks() -> None:
    data = {
        "_id": 12345,
        "genres": "Drama, Romance",
        "year": "invalid-year",
        "imdb_rating": "8.1",
        "imdb_votes": "invalid-votes",
    }
    movie = Movie.from_dict(data)
    assert movie.id == "12345"
    assert movie.year is None
    assert movie.genres == ["Drama", "Romance"]
    assert movie.directors == []
    assert movie.cast == []
    assert movie.imdb_rating == 8.1
    assert movie.imdb_votes is None
    assert movie.title == ""


def test_review_from_dict_serialization() -> None:
    data = {
        "id": 9999,
        "movie_id": 12345,
        "user_id": 42,
        "rating": "4.5",
        "date": "2026-11-23T10:00:00Z",
        "comment": "Gran película",
    }
    review = Review.from_dict(data)
    assert isinstance(review.id, str)
    assert review.id == "9999"
    assert isinstance(review.movie_id, str)
    assert review.movie_id == "12345"
    assert isinstance(review.user_id, str)
    assert review.user_id == "42"
    assert review.rating == 4.5
    assert review.comment == "Gran película"
    assert review.is_imputed is False

    # Probar con flag is_imputed explícito
    review_imputed = Review.from_dict(data, is_imputed=True)
    assert review_imputed.is_imputed is True
