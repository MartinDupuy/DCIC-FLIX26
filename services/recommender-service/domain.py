from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Movie:
    id: str
    title: str = ""
    year: int | None = None
    genres: list[str] = field(default_factory=list)
    directors: list[str] = field(default_factory=list)
    cast: list[str] = field(default_factory=list)
    plot: str | None = None
    fullplot: str | None = None
    poster: str | None = None
    imdb_rating: float | None = None
    imdb_votes: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Movie":
        raw_id = data.get("id") or data.get("_id") or ""
        movie_id = str(raw_id).strip()

        raw_year = data.get("year")
        year = None
        if raw_year is not None:
            try:
                year = int(raw_year)
            except (ValueError, TypeError):
                year = None

        raw_genres = data.get("genres")
        genres: list[str] = []
        if isinstance(raw_genres, list):
            genres = [str(g).strip() for g in raw_genres if g is not None and str(g).strip()]
        elif isinstance(raw_genres, str) and raw_genres.strip():
            genres = [g.strip() for g in raw_genres.split(",") if g.strip()]

        raw_directors = data.get("directors") or []
        directors = [str(d).strip() for d in raw_directors if d is not None and str(d).strip()]
        raw_cast = data.get("cast") or []
        cast = [str(c).strip() for c in raw_cast if c is not None and str(c).strip()]

        imdb_obj = data.get("imdb")
        imdb_rating = None
        imdb_votes = None
        if isinstance(imdb_obj, dict):
            raw_rating = imdb_obj.get("rating")
            raw_votes = imdb_obj.get("votes")
            if raw_rating is not None:
                try:
                    imdb_rating = float(raw_rating)
                except (ValueError, TypeError):
                    imdb_rating = None
            if raw_votes is not None:
                try:
                    if isinstance(raw_votes, str):
                        raw_votes = raw_votes.replace(",", "").strip()
                    imdb_votes = int(raw_votes)
                except (ValueError, TypeError):
                    imdb_votes = None
        else:
            raw_rating = data.get("imdb_rating")
            if raw_rating is not None:
                try:
                    imdb_rating = float(raw_rating)
                except (ValueError, TypeError):
                    imdb_rating = None
            raw_votes = data.get("imdb_votes")
            if raw_votes is not None:
                try:
                    if isinstance(raw_votes, str):
                        raw_votes = raw_votes.replace(",", "").strip()
                    imdb_votes = int(raw_votes)
                except (ValueError, TypeError):
                    imdb_votes = None

        return cls(
            id=movie_id,
            title=str(data.get("title") or "").strip(),
            year=year,
            genres=genres,
            directors=directors,
            cast=cast,
            plot=data.get("plot"),
            fullplot=data.get("fullplot"),
            poster=data.get("poster"),
            imdb_rating=imdb_rating,
            imdb_votes=imdb_votes,
        )


@dataclass
class Review:
    id: str
    movie_id: str
    user_id: str
    rating: float = 0.0
    date: datetime | str | None = None
    comment: str | None = None
    is_imputed: bool = False

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        is_imputed: bool = False,
    ) -> "Review":
        raw_id = data.get("id") or data.get("_id") or ""
        review_id = str(raw_id).strip()

        raw_mid = data.get("movie_id") or ""
        movie_id = str(raw_mid).strip()

        raw_uid = data.get("user_id") or ""
        user_id = str(raw_uid).strip()

        raw_rating = data.get("rating")
        rating = 0.0
        if raw_rating is not None:
            try:
                rating = float(raw_rating)
            except (ValueError, TypeError):
                rating = 0.0

        imputed_flag = bool(data.get("is_imputed", is_imputed))

        return cls(
            id=review_id,
            movie_id=movie_id,
            user_id=user_id,
            rating=rating,
            date=data.get("date"),
            comment=data.get("comment"),
            is_imputed=imputed_flag,
        )
