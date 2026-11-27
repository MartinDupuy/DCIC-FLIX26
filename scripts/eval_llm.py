"""Evaluación offline de proveedores LLM sobre reseñas etiquetadas de dataset/reviews.json.gz."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import random
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
LLM_SERVICE_DIR = REPO_ROOT / "services" / "llm-service"
if str(LLM_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(LLM_SERVICE_DIR))

from flix_common.contracts.llm import (  # noqa: E402
    ImputationFailureReason,
    ReviewForImputation,
)
from provider import build_provider  # noqa: E402


def _extract_id(raw_id: Any) -> str:
    if isinstance(raw_id, dict) and "$oid" in raw_id:
        return str(raw_id["$oid"])
    return str(raw_id)


def load_sample_reviews(
    dataset_path: Path,
    limit: int = 50,
    seed: int = 42,
) -> list[tuple[ReviewForImputation, int]]:
    """Carga una muestra estratificada de reseñas con rating 1..5 desde reviews.json.gz."""
    by_rating: dict[int, list[tuple[ReviewForImputation, int]]] = defaultdict(list)
    with gzip.open(dataset_path, "rt", encoding="utf-8") as fh:
        for idx, line in enumerate(fh):
            if not line.strip():
                continue
            doc = json.loads(line)
            rating = doc.get("rating")
            comment = (doc.get("comment") or "").strip()
            if not isinstance(rating, int) or not (1 <= rating <= 5):
                continue
            if len(comment) < 20:
                continue
            rid = _extract_id(doc.get("_id") or f"rev_{idx}")
            item = ReviewForImputation(review_id=rid, review_text=comment)
            by_rating[rating].append((item, rating))

    rng = random.Random(seed)
    per_class = max(1, limit // 5)
    sample: list[tuple[ReviewForImputation, int]] = []
    for star in range(1, 6):
        pool = by_rating.get(star, [])
        rng.shuffle(pool)
        sample.extend(pool[:per_class])

    # Completar si limit no es múltiplo de 5
    if len(sample) < limit:
        seen = {item.review_id for item, _ in sample}
        rest = [
            pair
            for star in range(1, 6)
            for pair in by_rating.get(star, [])
            if pair[0].review_id not in seen
        ]
        rng.shuffle(rest)
        sample.extend(rest[: limit - len(sample)])

    return sample[:limit]


async def evaluate_provider(
    provider_name: str,
    model: str | None,
    base_url: str | None,
    sample: list[tuple[ReviewForImputation, int]],
    batch_size: int,
    concurrency: int,
) -> dict[str, Any]:
    """Ejecuta la evaluación por lotes usando el mismo proveedor y contrato de producción."""
    api_key = os.getenv("LLM_API_KEY")
    provider = build_provider(
        provider_name=provider_name,
        api_key=api_key,
        model=model,
        max_concurrency=concurrency,
        base_url=base_url,
    )

    truth = {rev.review_id: gt for rev, gt in sample}
    batches: list[list[ReviewForImputation]] = [
        [rev for rev, _ in sample[i : i + batch_size]]
        for i in range(0, len(sample), batch_size)
    ]

    sem = asyncio.Semaphore(max(1, concurrency))
    t0 = time.perf_counter()

    async def run_batch(idx: int, batch: list[ReviewForImputation]) -> Any:
        async with sem:
            return await provider.generate_ratings(batch, batch_id=f"eval_{idx}")

    batch_outputs = await asyncio.gather(
        *(run_batch(i, b) for i, b in enumerate(batches))
    )
    elapsed = time.perf_counter() - t0

    predicted: dict[str, int] = {}
    abstentions = 0
    unparseable = 0
    provider_errors = 0

    for payload, err in batch_outputs:
        if err is not None or payload is None:
            provider_errors += 1
            continue
        for res in payload.results:
            if res.rating is not None:
                predicted[res.review_id] = res.rating
            else:
                abstentions += 1
        for fail in payload.failed:
            if fail.reason == ImputationFailureReason.AMBIGUOUS:
                abstentions += 1
            elif fail.reason == ImputationFailureReason.UNPARSEABLE:
                unparseable += 1

    total = len(sample)
    valid_json_count = total - unparseable
    evaluated_count = len(predicted)

    exact = 0
    within_1 = 0
    abs_err_sum = 0
    confusion: dict[int, dict[int, int]] = {i: {j: 0 for j in range(1, 6)} for i in range(1, 6)}

    for rid, pred in predicted.items():
        gt = truth[rid]
        confusion[gt][pred] += 1
        diff = abs(pred - gt)
        abs_err_sum += diff
        if diff == 0:
            exact += 1
        if diff <= 1:
            within_1 += 1

    return {
        "provider": provider.provider_name,
        "model": provider.model,
        "total": total,
        "valid_json_pct": round((valid_json_count / total) * 100, 2) if total else 0.0,
        "evaluated": evaluated_count,
        "abstentions": abstentions,
        "unparseable": unparseable,
        "provider_errors": provider_errors,
        "exact_acc_pct": round((exact / evaluated_count) * 100, 2) if evaluated_count else 0.0,
        "within_1_pct": round((within_1 / evaluated_count) * 100, 2) if evaluated_count else 0.0,
        "mae": round(abs_err_sum / evaluated_count, 3) if evaluated_count else None,
        "elapsed_sec": round(elapsed, 2),
        "sec_per_review": round(elapsed / total, 3) if total else 0.0,
        "confusion": confusion,
    }


def print_report(metrics: dict[str, Any]) -> None:
    print("=" * 68)
    print(f"Evaluación LLM offline | provider={metrics['provider']} | model={metrics['model']}")
    print("=" * 68)
    print(f"Muestra total          : {metrics['total']}")
    print(
        f"JSON válido            : {metrics['valid_json_pct']}% "
        f"(no parseables={metrics['unparseable']})"
    )
    print(
        f"Imputadas / Abstenc.   : {metrics['evaluated']} / {metrics['abstentions']} "
        f"(errores lote={metrics['provider_errors']})"
    )
    print(f"Acierto exacto         : {metrics['exact_acc_pct']}%")
    print(f"Acierto dentro de +-1  : {metrics['within_1_pct']}%")
    print(f"MAE                    : {metrics['mae']}")
    print(
        f"Tiempo total / latencia: {metrics['elapsed_sec']} s "
        f"({metrics['sec_per_review']} s/reseña)"
    )
    print("\nMatriz de confusión (fila=real, col=predicho):")
    print("      " + "  ".join(f"P={j}" for j in range(1, 6)))
    for gt in range(1, 6):
        row = "  ".join(f"{metrics['confusion'][gt][p]:3d}" for p in range(1, 6))
        print(f"R={gt} | {row}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluación offline de modelos LLM (F3)")
    parser.add_argument("--provider", default="ollama", choices=["ollama", "gemini"])
    parser.add_argument("--model", default=None)
    parser.add_argument("--base-url", default="http://localhost:11434")
    parser.add_argument("--dataset", default=str(REPO_ROOT / "dataset" / "reviews.json.gz"))
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    sample = load_sample_reviews(Path(args.dataset), limit=args.limit, seed=args.seed)
    metrics = asyncio.run(
        evaluate_provider(
            provider_name=args.provider,
            model=args.model,
            base_url=args.base_url,
            sample=sample,
            batch_size=args.batch_size,
            concurrency=args.concurrency,
        )
    )
    print_report(metrics)


if __name__ == "__main__":
    main()
