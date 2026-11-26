from content_index import ContentIndex
from domain import Movie, Review
from popularity import PopularityIndex
from svd_model import SVDCollaborativeModel
from user_recommender import UserRecommenderIndex


def test_user_profile_mean_centering_and_exclusion() -> None:
    movies = [
        Movie(
            id="m_nolan_sci",
            title="Inception",
            genres=["Sci-Fi", "Action"],
            directors=["Christopher Nolan"],
        ),
        Movie(
            id="m_comedy",
            title="Old Comedy",
            genres=["Comedy"],
            directors=["Director C"],
        ),
        Movie(
            id="m_drama_disliked",
            title="Boring Drama",
            genres=["Drama"],
            directors=["Director D"],
        ),
        # Película candidata a recomendar (Sci-Fi Nolan)
        Movie(
            id="m_interstellar",
            title="Interstellar",
            genres=["Sci-Fi", "Adventure"],
            directors=["Christopher Nolan"],
        ),
        # Película candidata de comedia
        Movie(
            id="m_another_comedy",
            title="Another Comedy",
            genres=["Comedy"],
            directors=["Director C"],
        ),
    ]

    reviews = [
        # u1 le encantó Nolan Sci-Fi (10), regular la comedia (5), odió el drama (1)
        # Media = (10 + 5 + 1) / 3 = 5.33
        # Solo m_nolan_sci tiene peso centrado > 0 (10 - 5.33 = 4.67)
        Review(id="r1", movie_id="m_nolan_sci", user_id="u1", rating=10.0),
        Review(id="r2", movie_id="m_comedy", user_id="u1", rating=5.0),
        Review(id="r3", movie_id="m_drama_disliked", user_id="u1", rating=1.0),
    ]

    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=10.0)
    user_idx = UserRecommenderIndex(content_idx, pop_idx, reviews, top_n=5)

    recs = user_idx.get_recommendations("u1", limit=5)
    rec_ids = [r.movie_id for r in recs]

    # 1. Las películas ya vistas NUNCA deben aparecer en recomendaciones
    assert "m_nolan_sci" not in rec_ids
    assert "m_comedy" not in rec_ids
    assert "m_drama_disliked" not in rec_ids

    # 2. La primera recomendación debe ser m_interstellar (afín a la única calificada > media)
    assert recs[0].movie_id == "m_interstellar"
    assert recs[0].strategy == "content"
    assert recs[0].source_movie_id == "m_nolan_sci"
    assert recs[0].source_movie_title == "Inception"
    assert "Sci-Fi" in recs[0].shared_genres
    assert "Christopher Nolan" in recs[0].shared_directors


def test_user_with_single_review_fallback() -> None:
    movies = [
        Movie(id="m1", title="First Film", genres=["Animation", "Family"]),
        Movie(id="m2", title="Similar Family Film", genres=["Animation", "Family"]),
        Movie(id="m3", title="Horror Film", genres=["Horror"]),
    ]
    # Usuario con 1 sola reseña positiva (5.0). Rating centrado daría 0, fallback usa peso 1.0
    reviews = [
        Review(id="r1", movie_id="m1", user_id="u_single", rating=5.0),
    ]

    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=10.0)
    user_idx = UserRecommenderIndex(content_idx, pop_idx, reviews, top_n=3)

    recs = user_idx.get_recommendations("u_single", limit=2)
    assert len(recs) >= 1
    assert recs[0].movie_id == "m2"
    assert recs[0].strategy == "content"
    assert recs[0].source_movie_id == "m1"
    assert "Animation" in recs[0].shared_genres


def test_cold_start_unknown_user_and_only_negative_user() -> None:
    movies = [
        Movie(id="m1", title="Hit 1", imdb_rating=8.5, imdb_votes=1000),
        Movie(id="m2", title="Hit 2", imdb_rating=8.0, imdb_votes=800),
        Movie(id="m3", title="Low Rated", imdb_rating=2.0, imdb_votes=10),
    ]
    reviews = [
        # Usuario que solo calificó con 1.0
        Review(id="r1", movie_id="m3", user_id="u_unhappy", rating=1.0),
    ]

    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=100.0)
    user_idx = UserRecommenderIndex(content_idx, pop_idx, reviews, top_n=2)

    # 1. Usuario desconocido (no registrado en known_user_ids): devuelve None
    assert user_idx.get_recommendations("u_non_existent", limit=2) is None
    assert user_idx.get_recommendations_enriched("u_non_existent", limit=2) is None

    # 2. Usuario conocido pero sin historial (cold start): devuelve populares
    user_idx.register_user("u_cold_start")
    cold_recs = user_idx.get_recommendations("u_cold_start", limit=2)
    assert cold_recs is not None
    assert len(cold_recs) == 2
    assert cold_recs[0].strategy == "popular"
    assert cold_recs[0].source_movie_id is None
    assert cold_recs[0].movie_id == "m1"

    # 3. Usuario unhappy: no tiene ratings positivos para armar perfil, cae a popular
    unhappy_recs = user_idx.get_recommendations("u_unhappy", limit=2)
    assert unhappy_recs is not None
    assert len(unhappy_recs) == 2
    assert unhappy_recs[0].strategy == "popular"


def test_get_recommendations_enriched_format() -> None:
    movies = [
        Movie(id="m1", title="Source Film", genres=["Drama"]),
        Movie(id="m2", title="Recommended Drama", genres=["Drama"]),
    ]
    reviews = [
        Review(id="r1", movie_id="m1", user_id="u_rich", rating=5.0),
    ]

    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=10.0)
    user_idx = UserRecommenderIndex(content_idx, pop_idx, reviews, top_n=2)

    rich = user_idx.get_recommendations_enriched("u_rich", limit=1)
    assert len(rich) == 1
    item = rich[0]

    assert item["movie"].id == "m2"
    assert item["strategy"] == "content"
    assert "reason" in item
    assert item["reason"]["source_movie_id"] == "m1"
    assert item["reason"]["source_movie_title"] == "Source Film"
    assert item["reason"]["shared_genres"] == ["Drama"]


def test_user_recommender_rrf_popularity_blend() -> None:
    """Verifica que UserRecommenderIndex con w_popularity > 0 aplique fusión RRF."""
    movies = [
        Movie(id="m_fav", title="Sci-Fi A", genres=["Sci-Fi"], imdb_rating=5.0, imdb_votes=10),
        # m_high_pop: muy alta popularidad pero sin relación de contenido
        Movie(id="m_high_pop", title="Hit Pop", genres=["Drama"], imdb_rating=9.5, imdb_votes=5000),
        # m_content_match: alta relación de contenido pero menor popularidad
        Movie(
            id="m_content_match",
            title="Sci-Fi B",
            genres=["Sci-Fi"],
            imdb_rating=6.0,
            imdb_votes=20,
        ),
    ]
    reviews = [
        Review(id="r1", movie_id="m_fav", user_id="u_rrf", rating=5.0),
    ]

    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=1.0)

    # 1. Con w_popularity = 0.0 (A+ puro): m_content_match es número 1
    user_idx_content = UserRecommenderIndex(
        content_idx, pop_idx, reviews, top_n=2, w_popularity=0.0
    )
    recs_c = user_idx_content.get_recommendations("u_rrf", limit=2)
    assert recs_c is not None
    assert recs_c[0].movie_id == "m_content_match"

    # 2. Con w_popularity = 1.0 y w_content = 0.0: m_high_pop es número 1
    user_idx_pop = UserRecommenderIndex(
        content_idx, pop_idx, reviews, top_n=2, w_content=0.0, w_popularity=1.0
    )
    recs_p = user_idx_pop.get_recommendations("u_rrf", limit=2)
    assert recs_p is not None
    assert recs_p[0].movie_id == "m_high_pop"

    # 3. Con blend equilibrado w_content=1.0, w_popularity=1.0: se devuelven ambas no vistas
    user_idx_blend = UserRecommenderIndex(
        content_idx, pop_idx, reviews, top_n=2, w_content=1.0, w_popularity=1.0
    )
    recs_b = user_idx_blend.get_recommendations("u_rrf", limit=2)
    assert recs_b is not None
    assert len(recs_b) == 2
    rec_ids = {r.movie_id for r in recs_b}
    assert rec_ids == {"m_high_pop", "m_content_match"}
    assert "m_fav" not in rec_ids


def test_user_recommender_svd_source_integration() -> None:
    """Verifica que UserRecommenderIndex integre SVD como fuente colaborativa en RRF."""
    movies = [
        Movie(id="m0", title="Film 0", genres=["Action"]),
        Movie(id="m1", title="Film 1", genres=["Comedy"]),
        Movie(id="m2", title="Film 2", genres=["Drama"]),
    ]
    train_reviews = [
        Review(id="r1", user_id="u1", movie_id="m0", rating=5.0),
        Review(id="r2", user_id="u1", movie_id="m1", rating=1.0),
        Review(id="r3", user_id="u2", movie_id="m0", rating=4.0),
        Review(id="r4", user_id="u2", movie_id="m1", rating=2.0),
        Review(id="r5", user_id="u2", movie_id="m2", rating=5.0),
    ]

    svd = SVDCollaborativeModel(variant="binarized", n_factors=1, random_state=42)
    svd.fit(movies, train_reviews)

    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=1.0)

    # u1 no vio m2. Con w_svd=1.0, m2 debe ser recomendada
    user_idx = UserRecommenderIndex(
        content_idx,
        pop_idx,
        train_reviews,
        svd_model=svd,
        w_content=1.0,
        w_svd=1.0,
        top_n=2,
    )
    recs = user_idx.get_recommendations("u1", limit=1)
    assert recs is not None
    assert len(recs) == 1
    assert recs[0].movie_id == "m2"


def test_user_recommender_dominant_source_reasons() -> None:
    """Verifica que el motivo refleje la fuente dominante: content, collaborative o popular."""
    movies = [
        Movie(id="m0", title="Film 0", genres=["Action"], directors=["Director A"]),
        Movie(id="m_cont", title="Film Cont", genres=["Action"], directors=["Director A"]),
        Movie(id="m_svd", title="Film SVD", genres=["Comedy"], directors=["Director B"]),
    ]
    train_reviews = [
        Review(id="r1", user_id="u1", movie_id="m0", rating=5.0),
        Review(id="r2", user_id="u2", movie_id="m0", rating=5.0),
        Review(id="r3", user_id="u2", movie_id="m_svd", rating=5.0),
    ]

    svd = SVDCollaborativeModel(variant="binarized", n_factors=1, random_state=42)
    svd.fit(movies, train_reviews)

    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=1.0)

    # 1. Con w_content=1.0, w_svd=0.0: recomendación domina por contenido
    idx_content = UserRecommenderIndex(
        content_idx, pop_idx, train_reviews, svd_model=svd, w_content=1.0, w_svd=0.0, top_n=2
    )
    enriched_c = idx_content.get_recommendations_enriched("u1", limit=2)
    assert enriched_c is not None
    assert enriched_c[0]["strategy"] == "content"
    assert enriched_c[0]["reason"]["strategy"] == "content"
    assert enriched_c[0]["reason"]["source_movie_title"] == "Film 0"

    # 2. Con w_content=0.0, w_svd=1.0: recomendación domina por colaborativo (SVD)
    idx_svd = UserRecommenderIndex(
        content_idx, pop_idx, train_reviews, svd_model=svd, w_content=0.0, w_svd=1.0, top_n=2
    )
    enriched_s = idx_svd.get_recommendations_enriched("u1", limit=2)
    assert enriched_s is not None
    assert enriched_s[0]["strategy"] == "collaborative"
    assert enriched_s[0]["reason"]["strategy"] == "collaborative"
    assert enriched_s[0]["reason"]["source_movie_id"] is None

    # 3. Usuario sin historial previo (cold start) -> popular
    idx_cold = UserRecommenderIndex(content_idx, pop_idx, train_reviews, known_user_ids={"u_cold"})
    enriched_cold = idx_cold.get_recommendations_enriched("u_cold", limit=2)
    assert enriched_cold is not None
    assert enriched_cold[0]["strategy"] == "popular"
    assert enriched_cold[0]["reason"]["strategy"] == "popular"


def _build_separated_genre_catalog() -> list[Movie]:
    catalog: list[Movie] = []
    specs = [
        ("Action", "Director Action", "explosive chase tactical mission rescue", 8.5, 1000),
        ("Comedy", "Director Comedy", "hilarious slapstick wedding misadventure", 7.5, 800),
        ("Horror", "Director Horror", "haunted mansion cursed ghost terror", 7.0, 600),
    ]
    for genre, director, plot_kw, rating, votes in specs:
        for i in range(12):
            catalog.append(
                Movie(
                    id=f"{genre.lower()}_{i}",
                    title=f"{genre} Film {i}",
                    genres=[genre],
                    directors=[director],
                    plot=f"{plot_kw} episode {i}",
                    imdb_rating=rating,
                    imdb_votes=votes + i,
                )
            )
    return catalog


def test_sanity_user_genre_preference_recommendations() -> None:
    movies = _build_separated_genre_catalog()
    seen_ids = {"action_0", "action_1"}
    reviews = [
        Review(id="r1", user_id="u_act", movie_id="action_0", rating=5.0),
        Review(id="r2", user_id="u_act", movie_id="action_1", rating=5.0),
    ]
    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=50.0)
    user_idx = UserRecommenderIndex(content_idx, pop_idx, reviews, top_n=10)

    recs = user_idx.get_recommendations("u_act", limit=10)
    assert recs is not None
    assert len(recs) == 10
    rec_ids = {r.movie_id for r in recs}
    assert rec_ids.isdisjoint(seen_ids)

    movies_by_id = {m.id: m for m in movies}
    action_count = sum(1 for r in recs if "Action" in movies_by_id[r.movie_id].genres)
    assert action_count >= 8


def test_sanity_similar_movies_same_genre_and_excludes_self() -> None:
    from neighbors import NeighborsIndex

    movies = _build_separated_genre_catalog()
    content_idx = ContentIndex(movies)
    neighbors_idx = NeighborsIndex(content_idx, top_k=10)

    similars = neighbors_idx.get_similar_ids("horror_0", limit=10)
    sim_ids = [mid for mid, _ in similars]
    assert "horror_0" not in sim_ids
    assert len(sim_ids) == 10

    movies_by_id = {m.id: m for m in movies}
    assert all("Horror" in movies_by_id[mid].genres for mid in sim_ids)


def test_sanity_user_without_history_gets_popularity_fallback() -> None:
    movies = _build_separated_genre_catalog()
    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=50.0)
    user_idx = UserRecommenderIndex(
        content_idx, pop_idx, [], known_user_ids={"u_no_history"}, top_n=10
    )

    recs = user_idx.get_recommendations("u_no_history", limit=10)
    assert recs is not None
    assert len(recs) == 10
    assert all(r.strategy == "popular" for r in recs)


def test_equivalence_without_svd_when_weight_is_zero() -> None:
    movies = _build_separated_genre_catalog()
    reviews = [
        Review(id="r1", user_id="u_eq", movie_id="action_0", rating=5.0),
        Review(id="r2", user_id="u_eq", movie_id="action_1", rating=4.5),
        Review(id="r3", user_id="u_other", movie_id="action_0", rating=5.0),
        Review(id="r4", user_id="u_other", movie_id="comedy_0", rating=5.0),
    ]
    content_idx = ContentIndex(movies)
    pop_idx = PopularityIndex(movies, min_votes=50.0)
    svd = SVDCollaborativeModel(variant="binarized", n_factors=1, random_state=42)
    svd.fit(movies, reviews)

    idx_with_svd_zero = UserRecommenderIndex(
        content_idx, pop_idx, reviews, svd_model=svd, w_svd=0.0, top_n=10
    )
    idx_without_svd = UserRecommenderIndex(
        content_idx, pop_idx, reviews, svd_model=None, w_svd=0.0, top_n=10
    )

    recs_with_svd = idx_with_svd_zero.get_recommendations_enriched("u_eq", limit=10)
    recs_without_svd = idx_without_svd.get_recommendations_enriched("u_eq", limit=10)
    assert recs_without_svd == recs_with_svd



