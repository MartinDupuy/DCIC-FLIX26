import numpy as np
from content_index import ContentIndex
from domain import Movie, Review
from evaluate import (
    evaluate_content_model,
    evaluate_random_model,
    partition_dataset,
)
from popularity import PopularityIndex


def _build_synthetic_signal_dataset() -> tuple[list[Movie], list[Review]]:
    specs = [
        ("Action", "Director A", "explosive chase tactical mission rescue", 0),
        ("Comedy", "Director C", "hilarious slapstick wedding misadventure", 100),
        ("Horror", "Director H", "haunted mansion cursed ghost terror", 200),
    ]
    movies: list[Movie] = []
    movies_by_genre: dict[str, list[str]] = {}
    for genre, director, plot_kw, offset in specs:
        movies_by_genre[genre] = []
        for i in range(25):
            mid = f"m_{offset + i}"
            movies_by_genre[genre].append(mid)
            movies.append(
                Movie(
                    id=mid,
                    title=f"{genre} Title {i}",
                    genres=[genre],
                    directors=[director],
                    plot=f"{plot_kw} chapter {i}",
                    imdb_rating=7.0,
                    imdb_votes=100,
                )
            )

    reviews: list[Review] = []
    genres_list = ["Action", "Comedy", "Horror"]
    rev_counter = 0
    for u_idx in range(60):
        uid = f"usr_{u_idx:04d}"
        pref_genre = genres_list[u_idx % 3]
        other_genre = genres_list[(u_idx + 1) % 3]
        pref_movies = movies_by_genre[pref_genre]
        other_movies = movies_by_genre[other_genre]

        # 5 reseñas positivas del género preferido + 2 negativas + 1 target positivo
        for step in range(5):
            rev_counter += 1
            reviews.append(
                Review(
                    id=f"rev_{rev_counter}",
                    user_id=uid,
                    movie_id=pref_movies[(u_idx + step) % len(pref_movies)],
                    rating=5.0,
                    date=f"2024-01-0{step + 1}",
                )
            )
        for step in range(2):
            rev_counter += 1
            reviews.append(
                Review(
                    id=f"rev_{rev_counter}",
                    user_id=uid,
                    movie_id=other_movies[(u_idx + step) % len(other_movies)],
                    rating=1.5,
                    date=f"2024-02-0{step + 1}",
                )
            )
        rev_counter += 1
        reviews.append(
            Review(
                id=f"rev_{rev_counter}",
                user_id=uid,
                movie_id=pref_movies[(u_idx + 10) % len(pref_movies)],
                rating=5.0,
                date="2024-03-01",
            )
        )

    return movies, reviews


def test_harness_discriminates_planted_signal_vs_permuted() -> None:
    movies, reviews = _build_synthetic_signal_dataset()

    train_revs, eval_records, _ = partition_dataset(movies, reviews, min_train_reviews=5)
    assert len(eval_records) == 60

    c_idx = ContentIndex(movies)
    p_idx = PopularityIndex(movies, min_votes=10.0)
    content_res = evaluate_content_model(
        movies, eval_records, c_idx, k=10, popularity_index=p_idx
    )
    random_res = evaluate_random_model(movies, eval_records, k=10)

    assert content_res.hit_rate > random_res.hit_rate + 0.15
    assert content_res.mean_percentile > 0.80

    # Al permutar aleatoriamente las películas entre reseñas, la señal desaparece
    rng = np.random.default_rng(42)
    shuffled_movie_ids = list(rng.permutation([r.movie_id for r in reviews]))
    permuted_reviews = [
        Review(
            id=r.id,
            user_id=r.user_id,
            movie_id=str(shuffled_movie_ids[i]),
            rating=r.rating,
            date=r.date,
            is_imputed=r.is_imputed,
        )
        for i, r in enumerate(reviews)
    ]

    _, perm_records, _ = partition_dataset(movies, permuted_reviews, min_train_reviews=5)
    perm_content = evaluate_content_model(
        movies, perm_records, c_idx, k=10, popularity_index=p_idx
    )
    perm_random = evaluate_random_model(movies, perm_records, k=10)

    assert perm_content.mean_percentile < content_res.mean_percentile - 0.20
    assert perm_content.percentile_ci[0] <= perm_random.percentile_ci[1]
    assert perm_random.percentile_ci[0] <= perm_content.percentile_ci[1]
