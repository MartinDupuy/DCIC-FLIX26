import uuid

from pydantic import BaseModel, Field, field_validator

from flix_common.messaging import BaseMessage


def _validate_uuid_string(v: str) -> str:
    try:
        uuid.UUID(str(v))
    except (ValueError, AttributeError, TypeError):
        raise ValueError("idempotency_key debe ser un UUID valido")
    return str(v)


class InteractionRequest(BaseModel):
    """Petición de interacción enviada desde el cliente o gateway."""

    user_id: str
    movie_id: str
    rating: int = Field(ge=1, le=5, description="Calificación entera de 1 a 5")
    comment: str = Field(default="", description="Comentario o crítica opcional")
    idempotency_key: str | None = Field(
        default=None,
        description="Identificador único opcional generado por el cliente",
    )

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, v: str | None) -> str | None:
        if v is not None:
            return _validate_uuid_string(v)
        return v


class UserInteractionPayload(BaseModel):
    """Carga útil de una interacción validada lista para ser encolada."""

    user_id: str
    movie_id: str
    rating: int = Field(ge=1, le=5, description="Calificación entera de 1 a 5")
    comment: str = Field(default="", description="Comentario o crítica")
    idempotency_key: str = Field(
        description="Identificador UUID obligatorio para idempotencia"
    )

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, v: str) -> str:
        return _validate_uuid_string(v)


class UserInteraction(BaseMessage):
    """Mensaje publicado en la cola 'interactions' por user-service."""

    source: str = "user-service"
    event_type: str = "interaction.created"
    payload: UserInteractionPayload
