import json
import uuid

from flix_common.rpc import (
    RPC_ERR_NOT_FOUND,
    RPC_ERR_TIMEOUT,
    RPC_ERR_UNAVAILABLE,
    RPC_TIMEOUT_BULK,
    RPC_TIMEOUT_DEFAULT,
    RpcError,
    RpcRequest,
    RpcResponse,
)


def test_rpc_constants():
    assert RPC_TIMEOUT_DEFAULT == 10
    assert RPC_TIMEOUT_BULK == 30
    assert RPC_ERR_NOT_FOUND == "NOT_FOUND"
    assert RPC_ERR_TIMEOUT == "TIMEOUT"
    assert RPC_ERR_UNAVAILABLE == "UNAVAILABLE"


def test_rpc_error_model():
    err = RpcError(code=RPC_ERR_NOT_FOUND, detail="Movie m123 not found")
    assert err.code == "NOT_FOUND"
    assert err.detail == "Movie m123 not found"
    assert err.retryable is False

    retryable_err = RpcError(
        code=RPC_ERR_UNAVAILABLE,
        detail="Provider busy",
        retryable=True,
    )
    assert retryable_err.retryable is True


def test_rpc_request_default_correlation_id():
    req = RpcRequest(
        source="catalog-service",
        event_type="rpc.data.read",
        reply_to="data.read.responses",
        operation="get_movie_by_id",
        payload={"movie_id": "m123"},
    )
    uuid_obj = uuid.UUID(req.correlation_id)
    assert str(uuid_obj) == req.correlation_id
    assert req.source == "catalog-service"
    assert req.reply_to == "data.read.responses"
    assert req.operation == "get_movie_by_id"
    assert req.payload["movie_id"] == "m123"


def test_rpc_request_explicit_correlation_id():
    custom_cid = "custom-cid-456"
    req = RpcRequest(
        source="catalog-service",
        event_type="rpc.data.read",
        correlation_id=custom_cid,
        reply_to="data.read.responses",
        operation="get_movies",
    )
    assert req.correlation_id == custom_cid


def test_rpc_request_json_roundtrip():
    req = RpcRequest(
        source="catalog-service",
        event_type="rpc.data.read",
        reply_to="data.read.responses",
        operation="get_movie_by_id",
        payload={"movie_id": "m123"},
    )
    json_str = req.model_dump_json()
    data = json.loads(json_str)

    restored = RpcRequest.model_validate(data)
    assert restored.correlation_id == req.correlation_id
    assert restored.reply_to == req.reply_to
    assert restored.operation == req.operation
    assert restored.payload == req.payload


def test_rpc_response_success():
    resp = RpcResponse(
        correlation_id="test-cid",
        success=True,
        data={"title": "Inception", "year": 2010},
    )
    assert resp.correlation_id == "test-cid"
    assert resp.success is True
    assert resp.data == {"title": "Inception", "year": 2010}
    assert resp.error is None
    assert resp.timestamp is not None


def test_rpc_response_error():
    err = RpcError(code=RPC_ERR_NOT_FOUND, detail="Not found")
    resp = RpcResponse(
        correlation_id="test-cid",
        success=False,
        error=err,
    )
    assert resp.success is False
    assert resp.data is None
    assert resp.error is not None
    assert resp.error.code == "NOT_FOUND"


def test_rpc_response_json_roundtrip():
    err = RpcError(
        code=RPC_ERR_TIMEOUT,
        detail="Request timed out",
        retryable=True,
    )
    resp = RpcResponse(
        correlation_id="cid-timeout",
        success=False,
        error=err,
    )
    json_str = resp.model_dump_json()
    data = json.loads(json_str)

    restored = RpcResponse.model_validate(data)
    assert restored.correlation_id == resp.correlation_id
    assert restored.success is False
    assert restored.error.code == RPC_ERR_TIMEOUT
    assert restored.error.retryable is True
