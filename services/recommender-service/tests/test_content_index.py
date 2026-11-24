import numpy as np
from content_index import ContentIndex
from domain import Movie, Review


def test_content_index_basic_and_normalization() -> None:
    movies = [
        Movie(
            id="m1",
            title="Sci-Fi Action Adventure",
            genres=["Action", "Sci-Fi"],
            directors=["Christopher Nolan"],
            cast=["Leonardo DiCaprio", "Joseph Gordon-Levitt"],
            plot="A thief who steals corporate secrets through dream-sharing technology.",
        ),
        Movie(
            id="m2",
            title="Space Journey",
            genres=["Sci-Fi", "Drama"],
            directors=["Christopher Nolan"],
            cast=["Matthew McConaughey", "Anne Hathaway"],
            plot="A team of explorers travel through a wormhole in space.",
        ),
        Movie(
            id="m3",
            title="Romantic Comedy",
            genres=["Comedy", "Romance"],
            directors=["Nora Ephron"],
            cast=["Meg Ryan", "Tom Hanks"],
            plot="Two business rivals fall in love anonymously online.",
        ),
    ]

    index = ContentIndex(movies)

    assert index.matrix is not None
    assert index.matrix.shape[0] == 3
    assert index.matrix.shape[1] > 0
    assert index.vocab_size > 0
    assert index.build_duration_s >= 0.0

    # Verificación de orden estable
    assert index.idx_to_movie_id[0] == "m1"
    assert index.idx_to_movie_id[1] == "m2"
    assert index.idx_to_movie_id[2] == "m3"
    assert index.movie_id_to_idx["m1"] == 0
    assert index.movie_id_to_idx["m2"] == 1
    assert index.movie_id_to_idx["m3"] == 2

    # Verificación de normalización L2 de las filas (norma == 1.0)
    for i in range(3):
        row = index.matrix[i].toarray()[0]
        norm = np.linalg.norm(row)
        assert np.isclose(norm, 1.0, atol=1e-5)

    # Verificación de similitud semántica coseno:
    # m1 (Nolan Sci-Fi) debe ser más similar a m2 que a m3
    v1 = index.get_vector("m1")
    v2 = index.get_vector("m2")
    v3 = index.get_vector("m3")

    assert v1 is not None and v2 is not None and v3 is not None
    sim_1_2 = float(v1.dot(v2.T).toarray()[0, 0])
    sim_1_3 = float(v1.dot(v3.T).toarray()[0, 0])

    assert sim_1_2 > sim_1_3
    assert sim_1_2 > 0.1  # Comparten Christopher Nolan y Sci-Fi


def test_content_index_missing_fields_tolerance() -> None:
    movies = [
        # Película sin sinopsis
        Movie(id="m1", title="No Plot Movie", genres=["Drama"], directors=["Director A"]),
        # Película totalmente vacía sin metadata
        Movie(id="m2", title="Empty Movie"),
        # Película con solo sinopsis
        Movie(id="m3", title="Only Plot Movie", plot="An enigmatic drifter arrives in town."),
    ]

    index = ContentIndex(movies)

    assert index.matrix is not None
    assert index.matrix.shape[0] == 3

    # Fila de m1 tiene norma 1
    norm_m1 = np.linalg.norm(index.matrix[0].toarray()[0])
    assert np.isclose(norm_m1, 1.0, atol=1e-5)

    # Fila de m2 (vacía) debe tener norma 0 sin lanzar error
    norm_m2 = np.linalg.norm(index.matrix[1].toarray()[0])
    assert norm_m2 == 0.0

    # Fila de m3 tiene norma 1
    norm_m3 = np.linalg.norm(index.matrix[2].toarray()[0])
    assert np.isclose(norm_m3, 1.0, atol=1e-5)


def test_content_index_custom_weights() -> None:
    movies = [
        Movie(id="m1", genres=["Comedy"], directors=["Director X"], plot="Hilarious funny story"),
        Movie(id="m2", genres=["Action"], directors=["Director X"], plot="Hilarious funny story"),
    ]

    # Con peso de director dominante
    index_dir = ContentIndex(
        movies,
        weights={"genres": 0.1, "directors": 10.0, "cast": 0.1, "plot": 0.1},
    )
    sim_dir = float(index_dir.get_vector("m1").dot(index_dir.get_vector("m2").T).toarray()[0, 0])

    # Con peso de género dominante (no comparten género)
    index_gen = ContentIndex(
        movies,
        weights={"genres": 10.0, "directors": 0.1, "cast": 0.1, "plot": 0.1},
    )
    sim_gen = float(index_gen.get_vector("m1").dot(index_gen.get_vector("m2").T).toarray()[0, 0])

    assert sim_dir > sim_gen


def test_content_index_empty_movies_list() -> None:
    index = ContentIndex([])
    assert index.matrix is None
    assert index.vocab_size == 0
    assert index.get_vector("any") is None
    assert index.get_movie("any") is None


def test_review_soup_w_reviews_zero_identity() -> None:
    """Verifica que w_reviews=0.0 reproduzca exactamente el estado adoptado en C4 (A+ puro)."""
    movies = [
        Movie(id="m1", title="Film A", genres=["Drama"], plot="Deep emotional story"),
        Movie(id="m2", title="Film B", genres=["Action"], plot="Explosive thrill ride"),
    ]
    reviews = [
        Review(id="r1", movie_id="m1", user_id="u1", comment="Masterpiece storytelling"),
        Review(id="r2", movie_id="m2", user_id="u2", comment="Thrilling and loud"),
    ]

    index_pure = ContentIndex(movies)
    index_zero_weight = ContentIndex(movies, reviews=reviews, w_reviews=0.0)

    assert index_pure.matrix is not None and index_zero_weight.matrix is not None
    assert index_pure.matrix.shape == index_zero_weight.matrix.shape
    # Igualdad bit a bit de las matrices
    diff = np.abs((index_pure.matrix - index_zero_weight.matrix).toarray())
    assert np.max(diff) == 0.0
    assert index_zero_weight.vec_reviews is None


def test_review_soup_no_data_leakage_vocabulary() -> None:
    """Verifica que el vocabulario de review soup no contenga términos retenidos (N3/N8)."""
    movies = [
        Movie(id="m1", title="Film 1", genres=["Sci-Fi"]),
        Movie(id="m2", title="Film 2", genres=["Drama"]),
        Movie(id="m3", title="Film 3", genres=["Comedy"]),
    ]
    # Reseña de entrenamiento con término específico (en 1 de 3 películas, <= max_df=0.5)
    train_reviews = [
        Review(
            id="r1",
            movie_id="m1",
            user_id="u1",
            comment="cyberpunk futuristic visual universe",
        ),
        Review(id="r2", movie_id="m2", user_id="u2", comment="dramatic melancholy journey"),
    ]
    # Reseña de test que NUNCA debe entrar al índice
    test_held_out_review = Review(
        id="r_test",
        movie_id="m1",
        user_id="u_eval",
        comment="uniquetokenleakage9999 exclusive test term",
    )

    index = ContentIndex(movies, reviews=train_reviews, w_reviews=0.5)
    assert index.vec_reviews is not None
    vocab = index.vec_reviews.vocabulary_

    # Término de entrenamiento debe estar presente
    assert "cyberpunk" in vocab
    # Término exclusivo de la reseña de test retenida NUNCA debe estar en el vocabulario
    assert "uniquetokenleakage9999" not in vocab
    assert test_held_out_review.comment not in index.vec_reviews.vocabulary_


def test_review_soup_movie_without_reviews_fixed_denominator() -> None:
    """Verifica el denominador fijo N8 para películas sin reseñas.

    v = [w_meta * v_meta || w_reviews * v_rev] / sqrt(w_meta^2 + w_reviews^2)
    Para una película sin reseñas, v_rev = 0, y su norma debe ser w_meta / sqrt(w_meta^2 + w_rev^2).
    """
    movies = [
        Movie(id="m_with_rev", title="Reviewed Movie", genres=["Comedy"]),
        Movie(id="m_without_rev", title="Unreviewed Movie", genres=["Comedy"]),
    ]
    reviews = [
        Review(id="r1", movie_id="m_with_rev", user_id="u1", comment="hilarious laugh out loud"),
        Review(id="r2", movie_id="m_with_rev", user_id="u2", comment="hilarious comedy fun"),
    ]

    w_meta = 1.0
    w_reviews = 0.5
    expected_scale_meta = w_meta / np.sqrt(w_meta**2 + w_reviews**2)  # 1.0 / sqrt(1.25) ≈ 0.894427

    index = ContentIndex(movies, reviews=reviews, w_reviews=w_reviews, w_meta=w_meta)
    assert index.matrix is not None

    # Película sin reseñas
    v_unreviewed = index.matrix[1].toarray()[0]
    norm_unreviewed = float(np.linalg.norm(v_unreviewed))
    assert np.isclose(norm_unreviewed, expected_scale_meta, atol=1e-5)

    # Película con reseñas (norma completa == 1.0 si ambos bloques tienen texto)
    v_reviewed = index.matrix[0].toarray()[0]
    norm_reviewed = float(np.linalg.norm(v_reviewed))
    assert np.isclose(norm_reviewed, 1.0, atol=1e-5)

