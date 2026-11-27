"""Almacén versionado y atómico de artefactos del recomendador (F2).

Persiste índices precomputados en formato npz + JSON con manifiesto de huella
(data_version, configuración y conteos) y verificación de integridad SHA-256.
Nunca utiliza pickle.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from content_index import DEFAULT_WEIGHTS, ContentIndex
from domain import Movie, Review
from flix_common.logger import setup_logger
from fusion import DEFAULT_RRF_K, DEFAULT_W_CONTENT, DEFAULT_W_POPULARITY, DEFAULT_W_SVD
from neighbors import DEFAULT_BATCH_SIZE, DEFAULT_TOP_K_SIMILAR, NeighborsIndex
from popularity import DEFAULT_TOP_N_POPULAR, PopularityIndex
from scipy.sparse import load_npz, save_npz
from user_recommender import (
    DEFAULT_TOP_N_RECOMMENDATIONS,
    DEFAULT_USER_BATCH_SIZE,
    UserRecommendationItem,
    UserRecommenderIndex,
)

logger = setup_logger("recommender-service.artifact_store")

ARTIFACT_FORMAT_VERSION = 1
DEFAULT_ARTIFACTS_DIR = os.getenv("RECOMMENDER_ARTIFACTS_DIR", "/var/lib/recommender/artifacts")


def compute_config_hash(w_svd: float = DEFAULT_W_SVD) -> str:
    """Calcula un hash determinístico de los hiperparámetros activos del recomendador."""
    config_payload = {
        "format_version": ARTIFACT_FORMAT_VERSION,
        "content_weights": DEFAULT_WEIGHTS,
        "top_k_similar": DEFAULT_TOP_K_SIMILAR,
        "neighbors_batch_size": DEFAULT_BATCH_SIZE,
        "top_n_popular": DEFAULT_TOP_N_POPULAR,
        "top_n_recommendations": DEFAULT_TOP_N_RECOMMENDATIONS,
        "user_batch_size": DEFAULT_USER_BATCH_SIZE,
        "w_content": DEFAULT_W_CONTENT,
        "w_popularity": DEFAULT_W_POPULARITY,
        "w_svd": float(w_svd),
        "rrf_k": DEFAULT_RRF_K,
    }
    raw = json.dumps(config_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_fingerprint(
    data_version: str | None,
    movies_count: int,
    reviews_count: int,
    w_svd: float = DEFAULT_W_SVD,
) -> dict[str, Any]:
    """Construye la huella de validación para detectar cambios de versión o configuración."""
    return {
        "format_version": ARTIFACT_FORMAT_VERSION,
        "data_version": data_version or "v1",
        "config_hash": compute_config_hash(w_svd=w_svd),
        "movies_count": int(movies_count),
        "reviews_count": int(reviews_count),
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fsync_file(path: Path) -> None:
    with path.open("r+b") as fh:
        fh.flush()
        os.fsync(fh.fileno())


def _write_json_fsync(path: Path, data: Any) -> None:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with path.open("wb") as fh:
        fh.write(raw)
        fh.flush()
        os.fsync(fh.fileno())


class ArtifactStore:
    """Almacén en disco con escritura atómica y validación de checksums SHA-256."""

    ACTIVE_DIR_NAME = "current"

    def __init__(self, base_dir: str | Path = DEFAULT_ARTIFACTS_DIR) -> None:
        self.base_dir = Path(base_dir)
        self.active_dir = self.base_dir / self.ACTIVE_DIR_NAME

    def save(
        self,
        fingerprint: dict[str, Any],
        content_index: ContentIndex,
        neighbors_index: NeighborsIndex,
        popularity_index: PopularityIndex,
        user_recommender_index: UserRecommenderIndex,
    ) -> Path:
        """Persiste todos los artefactos de forma atómica en un directorio temporal + os.replace."""
        if content_index.matrix is None:
            raise ValueError("No se puede persistir ContentIndex sin matriz TF-IDF.")

        self.base_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir = self.base_dir / f".tmp_{uuid.uuid4().hex[:8]}"
        backup_dir = self.base_dir / f".bak_{uuid.uuid4().hex[:8]}"
        tmp_dir.mkdir(parents=True, exist_ok=True)

        try:
            content_path = tmp_dir / "content_matrix.npz"
            save_npz(content_path, content_index.matrix)
            _fsync_file(content_path)

            neighbors_path = tmp_dir / "neighbors.npz"
            np.savez(
                neighbors_path,
                top_indices=neighbors_index.top_indices,
                top_scores=neighbors_index.top_scores,
                neighbor_counts=neighbors_index.neighbor_counts,
            )
            _fsync_file(neighbors_path)

            recs_serialized = {
                uid: [asdict(item) for item in items]
                for uid, items in user_recommender_index.user_recommendations.items()
            }
            meta_payload = {
                "movie_ids": [
                    content_index.idx_to_movie_id[i]
                    for i in range(len(content_index.idx_to_movie_id))
                ],
                "vocab_size": int(content_index.vocab_size),
                "neighbors_top_k": int(neighbors_index.top_k),
                "popularity": {
                    "c": float(popularity_index.c),
                    "m": float(popularity_index.m),
                    "default_top_n": int(popularity_index.default_top_n),
                    "ranked_movie_ids": popularity_index.ranked_movie_ids,
                    "scores": popularity_index.scores,
                },
                "user_recommender": {
                    "top_n": int(user_recommender_index.top_n),
                    "known_user_ids": sorted(user_recommender_index.known_user_ids),
                    "user_recommendations": recs_serialized,
                },
            }
            meta_path = tmp_dir / "recommendations.json"
            _write_json_fsync(meta_path, meta_payload)

            checksums = {
                "content_matrix.npz": _sha256_file(content_path),
                "neighbors.npz": _sha256_file(neighbors_path),
                "recommendations.json": _sha256_file(meta_path),
            }
            manifest = {
                **fingerprint,
                "checksums": checksums,
            }
            manifest_path = tmp_dir / "manifest.json"
            _write_json_fsync(manifest_path, manifest)

            if self.active_dir.exists():
                os.replace(self.active_dir, backup_dir)
            os.replace(tmp_dir, self.active_dir)
            if backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)

            logger.info(
                f"Artefactos persistidos atómicamente en {self.active_dir} "
                f"(version={fingerprint.get('data_version')}, "
                f"films={fingerprint.get('movies_count')}, "
                f"reviews={fingerprint.get('reviews_count')})."
            )
            return self.active_dir
        except Exception:
            if not self.active_dir.exists() and backup_dir.exists():
                os.replace(backup_dir, self.active_dir)
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise

    def load(
        self,
        expected_fingerprint: dict[str, Any],
        movies: list[Movie],
        reviews: list[Review],
    ) -> tuple[ContentIndex, NeighborsIndex, PopularityIndex, UserRecommenderIndex] | None:
        """Carga artefactos si existen, coinciden con la huella y pasan verificación SHA-256."""
        manifest_path = self.active_dir / "manifest.json"
        if not manifest_path.exists():
            return None

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(f"Manifiesto de artefactos ilegible, se reconstruirá: {exc}")
            return None

        for key in (
            "format_version",
            "data_version",
            "config_hash",
            "movies_count",
            "reviews_count",
        ):
            if manifest.get(key) != expected_fingerprint.get(key):
                logger.info(
                    f"Huella de artefactos desactualizada en '{key}' "
                    f"(disco={manifest.get(key)!r} != esperado={expected_fingerprint.get(key)!r})."
                )
                return None

        checksums = manifest.get("checksums")
        if not isinstance(checksums, dict):
            logger.warning("Manifiesto sin tabla de checksums; reconstruyendo.")
            return None

        required_files = ("content_matrix.npz", "neighbors.npz", "recommendations.json")
        for fname in required_files:
            fpath = self.active_dir / fname
            if not fpath.exists():
                logger.warning(f"Archivo de artefacto faltante ({fname}); reconstruyendo.")
                return None
            if _sha256_file(fpath) != checksums.get(fname):
                logger.warning(f"Checksum SHA-256 inválido en {fname}; reconstruyendo.")
                return None

        try:
            matrix = load_npz(self.active_dir / "content_matrix.npz")
            with np.load(self.active_dir / "neighbors.npz", allow_pickle=False) as nb_npz:
                top_indices = np.array(nb_npz["top_indices"], copy=True)
                top_scores = np.array(nb_npz["top_scores"], copy=True)
                neighbor_counts = np.array(nb_npz["neighbor_counts"], copy=True)
            meta_raw = (self.active_dir / "recommendations.json").read_text(encoding="utf-8")
            meta = json.loads(meta_raw)
        except Exception as exc:
            logger.warning(f"Error leyendo artefactos persistidos ({exc}); reconstruyendo.")
            return None

        movie_ids: list[str] = meta.get("movie_ids", [])
        if len(movie_ids) != len(movies) or matrix.shape[0] != len(movies):
            logger.warning(
                "Inconsistencia de dimensiones entre artefacto y películas; reconstruyendo."
            )
            return None

        # Reconstruir ContentIndex sin recalcular TF-IDF
        content_index = ContentIndex(movies=[], reviews=[])
        content_index.movies = movies
        content_index.reviews = reviews
        content_index.movie_id_to_idx = {mid: i for i, mid in enumerate(movie_ids)}
        content_index.idx_to_movie_id = dict(enumerate(movie_ids))
        content_index.movies_by_id = {m.id: m for m in movies}
        content_index.matrix = matrix
        content_index.vocab_size = int(meta.get("vocab_size", matrix.shape[1]))

        # Reconstruir NeighborsIndex sin recalcular similitudes
        neighbors_index = NeighborsIndex.__new__(NeighborsIndex)
        neighbors_index.content_index = content_index
        neighbors_index.top_k = int(meta.get("neighbors_top_k", DEFAULT_TOP_K_SIMILAR))
        neighbors_index.batch_size = DEFAULT_BATCH_SIZE
        neighbors_index.movie_id_to_idx = content_index.movie_id_to_idx
        neighbors_index.idx_to_movie_id = content_index.idx_to_movie_id
        neighbors_index.top_indices = top_indices
        neighbors_index.top_scores = top_scores
        neighbors_index.neighbor_counts = neighbor_counts
        neighbors_index.build_duration_s = 0.0

        # Reconstruir PopularityIndex sin recalcular percentiles
        pop_meta = meta["popularity"]
        popularity_index = PopularityIndex(movies=[], min_votes=None)
        popularity_index.movies = movies
        popularity_index.movies_by_id = content_index.movies_by_id
        popularity_index.default_top_n = int(pop_meta.get("default_top_n", DEFAULT_TOP_N_POPULAR))
        popularity_index.c = float(pop_meta["c"])
        popularity_index.m = float(pop_meta["m"])
        popularity_index.scores = {str(k): float(v) for k, v in pop_meta["scores"].items()}
        popularity_index.ranked_movie_ids = list(pop_meta["ranked_movie_ids"])
        popularity_index.build_duration_s = 0.0

        # Reconstruir UserRecommenderIndex sin recalcular perfiles ni lotes matriciales
        ur_meta = meta["user_recommender"]
        user_rec = UserRecommenderIndex.__new__(UserRecommenderIndex)
        user_rec.content_index = content_index
        user_rec.popularity_index = popularity_index
        user_rec.reviews = reviews
        user_rec.top_n = int(ur_meta.get("top_n", DEFAULT_TOP_N_RECOMMENDATIONS))
        user_rec.batch_size = DEFAULT_USER_BATCH_SIZE
        user_rec.known_user_ids = set(ur_meta.get("known_user_ids", []))
        user_rec.w_content = DEFAULT_W_CONTENT
        user_rec.w_popularity = DEFAULT_W_POPULARITY
        user_rec.svd_model = None
        user_rec.w_svd = float(expected_fingerprint.get("w_svd", DEFAULT_W_SVD))
        user_rec.rrf_k = DEFAULT_RRF_K
        user_rec.user_recommendations = {
            uid: [UserRecommendationItem(**item) for item in items]
            for uid, items in ur_meta.get("user_recommendations", {}).items()
        }
        user_rec.user_count = len(user_rec.user_recommendations)
        user_rec.build_duration_s = 0.0

        return content_index, neighbors_index, popularity_index, user_rec
