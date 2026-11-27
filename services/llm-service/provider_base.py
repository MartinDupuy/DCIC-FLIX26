"""Interfaz común para proveedores LLM (imputación por lotes y completado genérico)."""

from typing import Protocol, runtime_checkable

from flix_common.contracts.llm import (
    LlmBatchError,
    LlmImputationResponsePayload,
    ReviewForImputation,
)


@runtime_checkable
class LlmProvider(Protocol):
    """Contrato común que deben implementar los proveedores LLM (Gemini, Ollama, etc.)."""

    provider_name: str
    model: str

    async def generate_ratings(
        self,
        reviews: list[ReviewForImputation],
        batch_id: str,
    ) -> tuple[LlmImputationResponsePayload | None, LlmBatchError | None]:
        """Imputa calificaciones (1..5) y justificaciones para un lote de reseñas."""
        ...

    async def complete(
        self,
        user_prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
        response_mime_type: str | None = "application/json",
    ) -> tuple[str | None, LlmBatchError | None]:
        """Ejecuta una generación de texto/JSON genérica para traducción y chat."""
        ...
