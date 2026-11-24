from pydantic import BaseModel, Field


class MovieCard(BaseModel):
    """Tarjeta de película embebida para respuestas de recomendación."""

    id: str
    title: str = ""
    year: int | None = None
    genres: list[str] = Field(default_factory=list)
    poster: str | None = None
    imdb_rating: float | None = None


class RecommendationReason(BaseModel):
    """Explicación estructurada del motivo de una recomendación."""

    strategy: str = "content"  # "content" | "collaborative" | "popular"
    source_movie_id: str | None = None
    source_movie_title: str | None = None
    shared_genres: list[str] = Field(default_factory=list)
    shared_directors: list[str] = Field(default_factory=list)
    shared_cast: list[str] = Field(default_factory=list)


class RecommendationItem(BaseModel):
    """Elemento individual de recomendación con tarjeta embebida y motivo."""

    movie: MovieCard
    score: float
    strategy: str  # "content" | "collaborative" | "popular"
    reason: RecommendationReason
