import numpy as np
from content_index import ContentIndex
from domain import Movie
from neighbors import DEFAULT_TOP_K_SIMILAR, NeighborsIndex


def test_neighbors_basic_and_self_exclusion() -> None:
    movies = [
        # m1 y m2 comparten director y género
        Movie(
            id="m1",
            title="Inception",
            genres=["Sci-Fi", "Action"],
            directors=["Christopher Nolan"],
            plot="A thief who steals corporate secrets through dream-sharing.",
        ),
        Movie(
            id="m2",
            title="Interstellar",
            genres=["Sci-Fi", "Drama"],
            directors=["Christopher Nolan"],
            plot="A team of explorers travel through a wormhole in space.",
        ),
        # m3 comparte género Sci-Fi con m1 y m2
        Movie(
            id="m3",
            title="Blade Runner 2049",
            genres=["Sci-Fi", "Mystery"],
            directors=["Denis Villeneuve"],
            plot="A young blade runner unearths a long-buried secret.",
        ),
        # m4 no comparte género ni director ni plot con los anteriores
        Movie(
            id="m4",
            title="The Grand Budapest Hotel",
            genres=["Comedy"],
            directors=["Wes Anderson"],
            plot="A legendary concierge at a famous European hotel.",
        ),
    ]

    content_index = ContentIndex(movies)
    neighbors_index = NeighborsIndex(content_index, top_k=5, batch_size=2)

    # 1. Ninguna película debe tenerse a sí misma como vecina
    for m in movies:
        similar = neighbors_index.get_similar_ids(m.id, limit=10)
        sim_ids = [item[0] for item in similar]
        assert m.id not in sim_ids

    # 2. m1 debe tener como vecino más similar a m2 (Nolan + Sci-Fi)
    sim_m1 = neighbors_index.get_similar_ids("m1", limit=10)
    assert len(sim_m1) >= 2
    top_neighbor, top_score = sim_m1[0]
    assert top_neighbor == "m2"
    assert top_score > 0.3

    # Segundo vecino de m1 debe ser m3 (Sci-Fi)
    second_neighbor, second_score = sim_m1[1]
    assert second_neighbor == "m3"
    assert top_score > second_score

    # 3. m4 (Comedia de Wes Anderson) no debe tener similitud positiva con las de Sci-Fi
    sim_m4 = neighbors_index.get_similar_ids("m4", limit=10)
    assert len(sim_m4) == 0


def test_neighbors_match_brute_force_computation() -> None:
    """Verifica igualdad estricta entre NeighborsIndex por bloques y fuerza bruta matricial."""
    movies = [
        Movie(id="1", genres=["Action", "Adventure"], directors=["Spielberg"]),
        Movie(id="2", genres=["Action", "Sci-Fi"], directors=["Spielberg"]),
        Movie(id="3", genres=["Adventure", "Sci-Fi"], directors=["Lucas"]),
        Movie(id="4", genres=["Drama", "Romance"], directors=["Cameron"]),
        Movie(id="5", genres=["Action", "Drama"], directors=["Cameron"]),
        Movie(id="6", genres=["Animation"], directors=["Miyazaki"]),
    ]

    content_index = ContentIndex(movies)
    assert content_index.matrix is not None

    # Cálculo por fuerza bruta sobre la matriz densa completa
    dense_sim = content_index.matrix.dot(content_index.matrix.T).toarray()
    n_movies = len(movies)

    # Corremos con batch_size pequeño (2) para forzar múltiples bloques
    k = 3
    neighbors_index = NeighborsIndex(content_index, top_k=k, batch_size=2)

    for i in range(n_movies):
        m_id = movies[i].id
        row = dense_sim[i].copy()
        row[i] = -1.0  # Excluir self

        # Candidatos con score > 0
        valid_indices = np.where(row > 0.0)[0]
        valid_scores = row[valid_indices]

        # Ordenar por score desc, luego id asc
        sort_order = np.lexsort((valid_indices, -valid_scores))
        expected_indices = valid_indices[sort_order][:k]
        expected_scores = valid_scores[sort_order][:k]

        actual_pairs = neighbors_index.get_similar_ids(m_id, limit=k)
        assert len(actual_pairs) == len(expected_indices)

        for rank in range(len(actual_pairs)):
            act_id, act_score = actual_pairs[rank]
            exp_id = movies[expected_indices[rank]].id
            exp_score = expected_scores[rank]

            assert act_id == exp_id
            assert np.isclose(act_score, exp_score, atol=1e-5)


def test_neighbors_edge_cases_and_limits() -> None:
    # Caso 1: Lista vacía de películas
    empty_index = ContentIndex([])
    neighbors_empty = NeighborsIndex(empty_index)
    assert neighbors_empty.get_similar_ids("any") == []
    assert neighbors_empty.get_similar_movies("any") == []

    # Caso 2: Una sola película (no tiene vecinas posibles)
    single_movie = [Movie(id="single", title="Lone Movie", genres=["Drama"])]
    single_index = ContentIndex(single_movie)
    neighbors_single = NeighborsIndex(single_index)
    assert neighbors_single.get_similar_ids("single") == []

    # Caso 3: Película no existente
    movies = [
        Movie(id="a", genres=["Drama"]),
        Movie(id="b", genres=["Drama"]),
    ]
    idx = ContentIndex(movies)
    nb = NeighborsIndex(idx, top_k=DEFAULT_TOP_K_SIMILAR)
    assert nb.get_similar_ids("non_existing") == []

    # Caso 4: Parámetro limit
    assert len(nb.get_similar_ids("a", limit=0)) == 0
    assert len(nb.get_similar_ids("a", limit=1)) == 1

    # Caso 5: get_similar_movies enriquecido
    rich_res = nb.get_similar_movies("a", limit=1)
    assert len(rich_res) == 1
    assert rich_res[0]["movie"].id == "b"
    assert rich_res[0]["score"] > 0.0
