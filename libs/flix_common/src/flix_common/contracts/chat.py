from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Constantes de Rutas (C-P5, §8)
# ---------------------------------------------------------------------------
ROUTE_CHAT = "/chat"
ROUTE_API_CHAT = "/api/chat"

# ---------------------------------------------------------------------------
# Límites Operativos E6b (E6b-P1, E6b-P3, E6b-P5, E6b-P6)
# ---------------------------------------------------------------------------
MAX_CHAT_MESSAGES = 12  # Máximo de mensajes en el historial aceptados por el servidor (E6b-P3)
MAX_MESSAGE_CONTENT_LENGTH = 800  # Longitud máxima por mensaje (E6b-P3)
MAX_CANDIDATES_RETRIEVED = 30  # Candidatos máximos de catalog-service (E6b-P1, E6b-P4)
MAX_CANDIDATES_CONTEXT = 15  # Candidatos máximos en contexto final al LLM (E6b-P1, E6b-P5)
MAX_OUTPUT_TOKENS = 600  # Límite de tokens de respuesta del modelo (E6b-P6)
CHAT_RATE_LIMIT_PER_MINUTE = 10  # Solicitudes de chat por minuto permitidas (E6b-P6)
MAX_CANDIDATE_OVERVIEW_LENGTH = 300  # Truncado de sinopsis en contexto (E6b-P5)


class ChatRole(StrEnum):
    """Rol de intervención en el diálogo conversacional."""

    USER = "user"
    ASSISTANT = "assistant"


class ChatIntent(StrEnum):
    """Intención identificada por el planificador (E6b-P1)."""

    RECOMMEND = "recommend"
    COMPARE = "compare"
    OTHER = "other"


class ChatErrorCode(StrEnum):
    """Códigos de error uniformes para el asistente cinéfilo según decisión C-P4."""

    LLM_NOT_CONFIGURED = "llm_not_configured"  # 503
    PROVIDER_UNAVAILABLE = "provider_unavailable"  # 503
    PROVIDER_RATE_LIMITED = "provider_rate_limited"  # 429 con Retry-After
    PROVIDER_TIMEOUT = "provider_timeout"  # 504
    INVALID_OUTPUT = "invalid_output"  # 502
    INVALID_REQUEST = "invalid_request"  # 400 / 422


class ChatMessage(BaseModel):
    """Mensaje individual en el historial de conversación (E6b-P3)."""

    model_config = ConfigDict(extra="forbid")

    role: ChatRole = Field(description="Emisor del mensaje (user o assistant)")
    content: str = Field(
        min_length=1,
        max_length=MAX_MESSAGE_CONTENT_LENGTH,
        description="Contenido del mensaje (máx. 800 caracteres)",
    )


class ChatPick(BaseModel):
    """Recomendación fundamentada en una película verificada del catálogo (E6b-P2, E6b-P5)."""

    model_config = ConfigDict(extra="ignore")

    movie_id: str = Field(description="Identificador único canónico de la película en catálogo")
    title: str = Field(description="Título original de la película en el catálogo")
    year: int | None = Field(default=None, description="Año de estreno de la película")
    justification: str = Field(description="Justificación cinematográfica de la recomendación")
    poster: str | None = Field(default=None, description="URL del poster si está disponible")


class ChatRequest(BaseModel):
    """Petición enviada al endpoint de chat del asistente cinéfilo (E6b-P2, E6b-P3)."""

    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(
        min_length=1,
        max_length=MAX_CHAT_MESSAGES,
        description="Historial de mensajes de la conversación actual (máx. 12)",
    )
    user_name: str | None = Field(
        default=None,
        max_length=100,
        description="Nombre del usuario si está identificado (opcional)",
    )
    preferred_language: str | None = Field(
        default="es",
        max_length=10,
        description="Idioma preferido para fallback si no se deduce del mensaje (E6b-P10)",
    )


class ChatResponse(BaseModel):
    """Respuesta completa y estructurada del asistente cinéfilo (E6b-P2)."""

    model_config = ConfigDict(extra="forbid")

    reply: str = Field(description="Texto conversacional explicativo generado por el asistente")
    picks: list[ChatPick] = Field(
        default_factory=list,
        description="Lista de películas recomendadas con fundamentación",
    )


class ChatErrorResponse(BaseModel):
    """Respuesta uniforme de error ante fallos del asistente (C-P4, E6b-P12)."""

    model_config = ConfigDict(extra="forbid")

    error: ChatErrorCode = Field(description="Código tipado de error")
    detail: str | None = Field(default=None, description="Mensaje explicativo para el cliente")
    retryable: bool = Field(default=False, description="Indica si la solicitud puede reintentarse")


class ChatPlannerResult(BaseModel):
    """Resultado estructurado generado por el planificador LLM en el paso 1 (E6b-P1)."""

    model_config = ConfigDict(extra="ignore")

    intent: ChatIntent = Field(
        default=ChatIntent.RECOMMEND,
        description="Intención detectada: recommend, compare u other",
    )
    genres: list[str] = Field(
        default_factory=list,
        description="Géneros cinematográficos de interés",
    )
    year_from: int | None = Field(
        default=None,
        description="Límite inferior para rango de años",
    )
    year_to: int | None = Field(
        default=None,
        description="Límite superior para rango de años",
    )
    min_rating: float | None = Field(
        default=None,
        description="Calificación mínima IMDb si fue requerida",
    )
    sort_by: str = Field(
        default="imdb_rating",
        description="Criterio de ordenamiento: imdb_rating o popularity",
    )
    keywords: list[str] = Field(
        default_factory=list,
        description="Palabras clave conceptuales extraídas del mensaje",
    )
    titles: list[str] = Field(
        default_factory=list,
        description="Títulos específicos de películas mencionados por el usuario",
    )
    direct_reply: str | None = Field(
        default=None,
        description="Respuesta directa si intent == other (E6b-P1)",
    )
