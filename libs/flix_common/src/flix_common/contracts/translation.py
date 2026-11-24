from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# Constantes de Rutas (C-P5)
# ---------------------------------------------------------------------------
ROUTE_TRANSLATE = "/translate"
ROUTE_API_TRANSLATE = "/api/translate"

# ---------------------------------------------------------------------------
# Límites Operativos E6a (E6a-P2, E6a-P4, E6a-P6)
# ---------------------------------------------------------------------------
MAX_TRANSLATE_ITEMS = 20  # Máximo de ítems por petición HTTP (E6a-P4)
MAX_ITEM_TEXT_LENGTH = 4000  # Máximo de caracteres por ítem individual (E6a-P4)
MAX_TOTAL_TEXT_LENGTH = 24000  # Máximo de caracteres totales acumulados por petición (E6a-P4)
MAX_PROTECTED_TERMS = 30  # Máximo de términos protegidos por petición (E6a-P6)
MAX_PROTECTED_TERM_LENGTH = 100  # Máximo de caracteres por término protegido (E6a-P6)

# Límites de lote interno en llm-service (E6a-P2)
LLM_BATCH_MAX_ITEMS = 12  # Máximo de ítems por llamada al proveedor LLM
LLM_BATCH_MAX_CHARS = 6000  # Máximo de caracteres acumulados por lote hacia el proveedor


class SupportedLanguage(StrEnum):
    """Idiomas soportados en DCIC-Flix26 según decisión E6a-P1."""

    SPANISH = "es"
    ENGLISH = "en"
    PORTUGUESE = "pt"
    FRENCH = "fr"
    GERMAN = "de"
    ITALIAN = "it"


DEFAULT_LANGUAGE = SupportedLanguage.SPANISH


class TranslationItemStatus(StrEnum):
    """Estado de procesamiento de cada ítem individual según E6a-P5."""

    OK = "ok"
    FAILED = "failed"


class TranslationErrorCode(StrEnum):
    """Códigos de error uniformes según decisión C-P4."""

    LLM_NOT_CONFIGURED = "llm_not_configured"  # 503
    PROVIDER_UNAVAILABLE = "provider_unavailable"  # 503
    PROVIDER_RATE_LIMITED = "provider_rate_limited"  # 429 con Retry-After
    INVALID_OUTPUT = "invalid_output"  # 502
    INVALID_REQUEST = "invalid_request"  # 400 / 422


class TranslateItem(BaseModel):
    """Ítem individual de texto a traducir."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        min_length=1,
        max_length=200,
        description="Identificador único del elemento (sinopsis, plot, review_id)",
    )
    text: str = Field(
        min_length=1,
        max_length=MAX_ITEM_TEXT_LENGTH,
        description="Texto original en su idioma fuente a traducir",
    )


class TranslateRequest(BaseModel):
    """Petición de traducción multilingüe enviada por el gateway a llm-service."""

    model_config = ConfigDict(extra="forbid")

    target_lang: SupportedLanguage = Field(
        description="Idioma de destino al que traducir los textos"
    )
    source_lang: SupportedLanguage | None = Field(
        default=None,
        description="Idioma de origen opcional (si se omite se asume 'en' o autodetect)",
    )
    items: list[TranslateItem] = Field(
        min_length=1,
        max_length=MAX_TRANSLATE_ITEMS,
        description=f"Lista de elementos a traducir (máx. {MAX_TRANSLATE_ITEMS})",
    )
    protected_terms: list[str] = Field(
        default_factory=list,
        max_length=MAX_PROTECTED_TERMS,
        description=(
            "Nombres propios, títulos y reparto que no deben traducirse "
            f"(máx. {MAX_PROTECTED_TERMS})"
        ),
    )

    @model_validator(mode="after")
    def validate_request_integrity(self) -> "TranslateRequest":
        # 1. Unicidad estricta de IDs
        ids = [item.id for item in self.items]
        if len(ids) != len(set(ids)):
            seen: set[str] = set()
            duplicates: set[str] = set()
            for item_id in ids:
                if item_id in seen:
                    duplicates.add(item_id)
                seen.add(item_id)
            raise ValueError(f"IDs duplicados en la petición de traducción: {sorted(duplicates)}")

        # 2. Límite acumulado de caracteres totales (E6a-P4: máx 24.000)
        total_chars = sum(len(item.text) for item in self.items)
        if total_chars > MAX_TOTAL_TEXT_LENGTH:
            raise ValueError(
                f"Longitud total acumulada de texto ({total_chars} caracteres) supera "
                f"el límite permitido de {MAX_TOTAL_TEXT_LENGTH} caracteres"
            )

        # 3. Límite individual por protected_term (E6a-P6: máx 100)
        for term in self.protected_terms:
            if len(term) > MAX_PROTECTED_TERM_LENGTH:
                raise ValueError(
                    f"El término protegido '{term[:20]}...' supera el máximo de "
                    f"{MAX_PROTECTED_TERM_LENGTH} caracteres"
                )

        return self


class TranslateItemResult(BaseModel):
    """Resultado de traducción de un ítem individual."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Identificador del ítem correspondiente a la solicitud")
    text: str = Field(description="Texto traducido exitosamente o texto original si falló")
    status: TranslationItemStatus = Field(
        description="Estado de la traducción ('ok' o 'failed')"
    )


class TranslateResponse(BaseModel):
    """Respuesta de traducción por lotes con soporte de resultados parciales (E6a-P5)."""

    model_config = ConfigDict(extra="forbid")

    items: list[TranslateItemResult] = Field(
        description="Resultados individuales de traducción preservando correspondencia de IDs"
    )


class TranslationErrorResponse(BaseModel):
    """Respuesta tipificada de error en la API de traducción según C-P4."""

    model_config = ConfigDict(extra="forbid")

    error: TranslationErrorCode = Field(description="Código tipificado del error")
    detail: str = Field(description="Mensaje legible de la falla")
    retry_after: int | None = Field(
        default=None,
        description="Segundos sugeridos antes de reintentar en caso de rate-limit (HTTP 429)",
    )
