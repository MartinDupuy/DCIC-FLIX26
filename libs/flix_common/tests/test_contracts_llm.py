import json

import pytest
from pydantic import ValidationError

from flix_common.contracts.llm import (
    IMPUTATION_MAX_BATCH_SIZE,
    IMPUTATION_MAX_JUSTIFICATION_LENGTH,
    IMPUTATION_MAX_TEXT_LENGTH,
    ImputationFailure,
    ImputationFailureReason,
    ImputedRating,
    LlmImputationRequest,
    LlmImputationRequestPayload,
    LlmImputationResponse,
    LlmImputationResponsePayload,
    ReviewForImputation,
)
from flix_common.messaging import BaseMessage
from flix_common.rpc import RPC_ERR_UNAVAILABLE, RpcError, RpcResponse


def test_llm_constants():
    assert IMPUTATION_MAX_BATCH_SIZE == 50
    assert IMPUTATION_MAX_TEXT_LENGTH == 4000
    assert IMPUTATION_MAX_JUSTIFICATION_LENGTH == 1000


def test_review_for_imputation_validation():
    # Válido con y sin movie_title
    r1 = ReviewForImputation(
        review_id="rev_1",
        review_text="Una obra maestra indiscutible.",
        movie_title="El Padrino",
    )
    assert r1.movie_title == "El Padrino"

    r2 = ReviewForImputation(
        review_id="rev_2",
        review_text="No me gustó nada.",
    )
    assert r2.movie_title is None

    # Texto vacío debe fallar
    with pytest.raises(ValidationError):
        ReviewForImputation(review_id="rev_3", review_text="")

    # Texto excesivamente largo debe fallar
    with pytest.raises(ValidationError):
        ReviewForImputation(
            review_id="rev_4",
            review_text="x" * (IMPUTATION_MAX_TEXT_LENGTH + 1),
        )


def test_imputed_rating_validation():
    # Válido
    r = ImputedRating(
        review_id="rev_1",
        rating=4,
        justification="Expresa elogios con ligeros reparos.",
    )
    assert r.rating == 4

    # Rating menor a 1
    with pytest.raises(ValidationError):
        ImputedRating(
            review_id="rev_1",
            rating=0,
            justification="Invalido",
        )

    # Rating mayor a 5
    with pytest.raises(ValidationError):
        ImputedRating(
            review_id="rev_1",
            rating=6,
            justification="Invalido",
        )

    # Justificación vacía
    with pytest.raises(ValidationError):
        ImputedRating(
            review_id="rev_1",
            rating=3,
            justification="",
        )


def test_imputation_failure_model():
    f = ImputationFailure(
        review_id="rev_bad",
        reason=ImputationFailureReason.RATE_LIMITED,
        detail="HTTP 429 quota exceeded",
    )
    assert f.reason == ImputationFailureReason.RATE_LIMITED
    assert f.detail == "HTTP 429 quota exceeded"


def test_llm_imputation_request_payload_limits():
    # Lote vacío no permitido
    with pytest.raises(ValidationError):
        LlmImputationRequestPayload(batch_id="b1", reviews=[])

    # Lote con duplicados no permitido
    r1 = ReviewForImputation(review_id="dup_id", review_text="A")
    r2 = ReviewForImputation(review_id="dup_id", review_text="B")
    with pytest.raises(ValidationError):
        LlmImputationRequestPayload(batch_id="b1", reviews=[r1, r2])

    # Lote válido
    valid = LlmImputationRequestPayload(
        batch_id="b1",
        reviews=[
            ReviewForImputation(review_id="r1", review_text="Genial"),
            ReviewForImputation(review_id="r2", review_text="Mala"),
        ],
    )
    assert len(valid.reviews) == 2


def test_llm_imputation_response_payload_overlap_validation():
    res = ImputedRating(review_id="r1", rating=5, justification="Gran film")
    fail = ImputationFailure(
        review_id="r1",
        reason=ImputationFailureReason.UNPARSEABLE,
    )

    # El mismo review_id no puede estar en results y failed
    with pytest.raises(ValidationError):
        LlmImputationResponsePayload(
            batch_id="b1",
            results=[res],
            failed=[fail],
        )

    # Lote parcial válido (r1 exitoso, r2 fallido)
    fail_r2 = ImputationFailure(
        review_id="r2",
        reason=ImputationFailureReason.AMBIGUOUS,
        detail="Texto neutral y contradictorio",
    )
    valid_resp = LlmImputationResponsePayload(
        batch_id="b1",
        results=[res],
        failed=[fail_r2],
    )
    assert len(valid_resp.results) == 1
    assert len(valid_resp.failed) == 1


def test_llm_imputation_roundtrip():
    req = LlmImputationRequest(
        payload=LlmImputationRequestPayload(
            batch_id="batch_100",
            reviews=[
                ReviewForImputation(
                    review_id="rev_10",
                    review_text="Increible direccion.",
                    movie_title="Inception",
                )
            ],
        )
    )
    json_req = req.model_dump_json()
    data_req = json.loads(json_req)

    # Compatible con BaseMessage y con tipo concreto
    generic_req = BaseMessage.model_validate(data_req)
    assert generic_req.event_type == "llm.imputation.request"
    typed_req = LlmImputationRequest.model_validate(data_req)
    assert typed_req.payload.batch_id == "batch_100"

    # Respuesta
    resp = LlmImputationResponse(
        payload=LlmImputationResponsePayload(
            batch_id="batch_100",
            results=[
                ImputedRating(
                    review_id="rev_10",
                    rating=5,
                    justification="Elogio enfatico a la direccion",
                )
            ],
        )
    )
    json_resp = resp.model_dump_json()
    data_resp = json.loads(json_resp)

    typed_resp = LlmImputationResponse.model_validate(data_resp)
    assert typed_resp.source == "llm-service"
    assert typed_resp.payload.results[0].rating == 5


def test_llm_global_failure_rpc_response():
    # Caso de fallo de todo el lote usando RpcResponse con UNAVAILABLE
    err = RpcError(
        code=RPC_ERR_UNAVAILABLE,
        detail="Proveedor LLM no responde tras reintentos",
        retryable=True,
    )
    rpc_resp = RpcResponse(
        correlation_id="corr_batch_100",
        success=False,
        error=err,
    )
    assert rpc_resp.success is False
    assert rpc_resp.error is not None
    assert rpc_resp.error.code == "UNAVAILABLE"
    assert rpc_resp.error.retryable is True
