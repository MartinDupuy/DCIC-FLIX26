import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from flix_common.messaging import BaseMessage

# Constantes de timeout (en segundos)
RPC_TIMEOUT_DEFAULT = 10
RPC_TIMEOUT_BULK = 30

# Códigos estándar de error RPC
RPC_ERR_NOT_FOUND = "NOT_FOUND"
RPC_ERR_TIMEOUT = "TIMEOUT"
RPC_ERR_INTERNAL = "INTERNAL"
RPC_ERR_VALIDATION_ERROR = "VALIDATION_ERROR"
RPC_ERR_UNAVAILABLE = "UNAVAILABLE"


class RpcError(BaseModel):
    """Detalle de un error ocurrido durante la ejecución de una llamada RPC."""

    code: str
    detail: str
    retryable: bool = False


class RpcRequest(BaseMessage):
    """Petición RPC genérica. Extiende BaseMessage con correlation_id y reply_to."""

    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    reply_to: str
    operation: str


class RpcResponse(BaseModel):
    """Respuesta RPC genérica."""

    correlation_id: str
    success: bool
    data: dict[str, Any] | list[Any] | None = None
    error: RpcError | None = None
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
