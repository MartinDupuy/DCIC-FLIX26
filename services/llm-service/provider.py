"""Módulo para integración asíncrona con el proveedor Google Gemini API."""

import asyncio
import logging
import os
import random
from typing import Any

import httpx
from flix_common.contracts.llm import (
    LLM_ERR_TIMEOUT,
    LLM_ERR_UNAVAILABLE,
    LlmBatchError,
    LlmImputationResponsePayload,
    ReviewForImputation,
)
from flix_common.logger import setup_logger
from ollama_provider import DEFAULT_OLLAMA_BASE_URL, DEFAULT_OLLAMA_MODEL, OllamaProvider
from parser import parse_imputation_response
from prompt import get_gemini_payload
from provider_base import LlmProvider

# Configuración de logging seguro (nunca registrar payloads con reseñas ni claves)
logger = setup_logger("llm-provider")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_LLM_PROVIDER = "ollama"
DEFAULT_LLM_MODEL = "gemini-2.5-flash"
DEFAULT_LLM_CONCURRENCY = max(1, int(os.getenv("LLM_CONCURRENCY", "4")))


class GeminiProvider:
    """Cliente asíncrono para la API de Google Gemini con control estricto de reintentos."""

    provider_name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: httpx.AsyncClient | None = None,
        timeout: float = 45.0,
        connect_timeout: float = 10.0,
        max_retries: int = 3,
        base_delay: float = 2.0,
        max_concurrency: int = DEFAULT_LLM_CONCURRENCY,
    ):
        self.api_key = api_key.strip() if api_key else None
        chosen_model = model.strip() if model else DEFAULT_LLM_MODEL
        self.model = chosen_model or DEFAULT_LLM_MODEL
        self._external_client = client
        self.timeout = httpx.Timeout(timeout, connect=connect_timeout)
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_concurrency = max(1, max_concurrency)
        self._semaphore = asyncio.Semaphore(self.max_concurrency)

    def _calculate_backoff(self, attempt: int) -> float:
        """Calcula el tiempo de espera exponencial con jitter."""
        if self.base_delay <= 0:
            return 0.0
        return (self.base_delay**attempt) + random.uniform(0.1, 0.5)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._external_client is not None:
            return self._external_client
        return httpx.AsyncClient(timeout=self.timeout)

    def _calculate_max_tokens(self, batch_size: int) -> int:
        """Calcula el presupuesto de tokens de salida según el tamaño del lote."""
        # ~80-100 tokens por reseña (id + rating + justificación concisa) + margen de seguridad
        return max(1024, min(8192, batch_size * 120 + 512))

    async def generate_ratings(
        self,
        reviews: list[ReviewForImputation],
        batch_id: str,
    ) -> tuple[LlmImputationResponsePayload | None, LlmBatchError | None]:
        """Envía el lote a Gemini y devuelve la respuesta parseada o un error de lote.

        Garantiza que errores fatales corten inmediatamente y errores transitorios
        reintenten con backoff.
        """
        # 1. Verificación previa de clave (sin tocar la red)
        if not self.api_key:
            logger.warning("Solicitud rechazada: LLM_API_KEY no configurada en el proveedor.")
            return None, LlmBatchError(
                code="MISSING_API_KEY",
                detail="LLM_API_KEY no configurada. No es posible invocar la API externa.",
                retryable=False,
            )

        if not reviews:
            return (
                LlmImputationResponsePayload(batch_id=batch_id, results=[], failed=[]),
                None,
            )

        max_tokens = self._calculate_max_tokens(len(reviews))
        payload = get_gemini_payload(reviews, max_output_tokens=max_tokens)
        url = f"{GEMINI_API_BASE}/{self.model}:generateContent"
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

        client = await self._get_client()
        should_close_client = self._external_client is None

        attempt = 0
        try:
            while attempt < self.max_retries:
                attempt += 1
                try:
                    logger.debug(
                        f"Invocando Gemini API para lote {batch_id} "
                        f"(intento {attempt}/{self.max_retries})"
                    )
                    async with self._semaphore:
                        resp = await client.post(url, json=payload, headers=headers)

                    # 200 OK: Respuesta exitosa
                    if resp.status_code == 200:
                        body: dict[str, Any] = resp.json()
                        candidates = body.get("candidates", [])
                        if not candidates:
                            return None, LlmBatchError(
                                code="EMPTY_RESPONSE",
                                detail="La API de Gemini devolvió una lista vacía de candidatos",
                                retryable=False,
                            )
                        parts = candidates[0].get("content", {}).get("parts", [])
                        raw_text = parts[0].get("text", "") if parts else ""
                        parsed_payload = parse_imputation_response(raw_text, reviews, batch_id)
                        return parsed_payload, None

                    # 429 Too Many Requests: Rate limit con backoff y respeto a Retry-After
                    if resp.status_code == 429:
                        retry_after = resp.headers.get("Retry-After")
                        delay: float
                        if retry_after:
                            try:
                                delay = float(retry_after) if self.base_delay > 0 else 0.0
                            except ValueError:
                                delay = self._calculate_backoff(attempt)
                        else:
                            delay = self._calculate_backoff(attempt)

                        logger.warning(
                            f"Rate limit (429) de Gemini API en lote {batch_id}. "
                            f"Esperando {delay:.1f}s antes de reintentar."
                        )
                        if attempt < self.max_retries:
                            await asyncio.sleep(delay)
                            continue
                        return None, LlmBatchError(
                            code="RATE_LIMITED",
                            detail=(
                                "Cuota o límite de tasa de Gemini API excedido tras agotar "
                                "reintentos"
                            ),
                            retryable=True,
                        )

                    # Errores 4xx definitivos (400 Bad Request, 401/403 Invalid Key,
                    # 404 Model Not Found)
                    if resp.status_code in (401, 403):
                        logger.error(
                            f"[INVALID_API_KEY] Clave de API de Gemini rechazada "
                            f"(HTTP {resp.status_code}) en lote {batch_id}"
                        )
                        return None, LlmBatchError(
                            code="INVALID_API_KEY",
                            detail=f"Clave inválida o sin permisos (HTTP {resp.status_code})",
                            retryable=False,
                        )

                    if resp.status_code == 404:
                        logger.error(
                            f"[MODEL_NOT_FOUND] Modelo '{self.model}' no disponible "
                            f"en Gemini API (HTTP 404) en lote {batch_id}"
                        )
                        return None, LlmBatchError(
                            code="MODEL_NOT_FOUND",
                            detail=(
                                f"Modelo '{self.model}' no encontrado o no disponible en "
                                f"Gemini API (HTTP 404)"
                            ),
                            retryable=False,
                        )

                    if 400 <= resp.status_code < 500:
                        logger.error(
                            f"Error de cliente HTTP {resp.status_code} desde Gemini API "
                            f"en lote {batch_id}"
                        )
                        return None, LlmBatchError(
                            code="CLIENT_ERROR",
                            detail=(
                                f"Error HTTP {resp.status_code} de la API de Gemini "
                                "(no reintentable)"
                            ),
                            retryable=False,
                        )

                    # Errores 5xx (500, 502, 503, 504): Transitorios del servidor
                    if resp.status_code >= 500:
                        delay = self._calculate_backoff(attempt)
                        logger.warning(
                            f"Fallo de servidor ({resp.status_code}) de Gemini API en lote "
                            f"{batch_id}. Reintentando en {delay:.1f}s."
                        )
                        if attempt < self.max_retries:
                            await asyncio.sleep(delay)
                            continue
                        return None, LlmBatchError(
                            code=LLM_ERR_UNAVAILABLE,
                            detail=(
                                f"Servicio Gemini API no disponible (HTTP {resp.status_code}) "
                                "tras agotar reintentos"
                            ),
                            retryable=True,
                        )

                except httpx.TimeoutException as te:
                    delay = self._calculate_backoff(attempt)
                    logger.warning(
                        f"Timeout de red ({te}) al consultar Gemini API en lote {batch_id}. "
                        f"Reintento {attempt}/{self.max_retries}."
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(delay)
                        continue
                    return None, LlmBatchError(
                        code=LLM_ERR_TIMEOUT,
                        detail="Timeout al conectar con la API de Gemini tras agotar reintentos",
                        retryable=True,
                    )

                except httpx.NetworkError as ne:
                    delay = self._calculate_backoff(attempt)
                    logger.warning(
                        f"Error de red ({ne}) al conectar con Gemini API en lote {batch_id}. "
                        f"Reintento {attempt}/{self.max_retries}."
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(delay)
                        continue
                    return None, LlmBatchError(
                        code=LLM_ERR_UNAVAILABLE,
                        detail=(
                            "Fallo de conectividad de red con la API de Gemini tras agotar "
                            "reintentos"
                        ),
                        retryable=True,
                    )

            return None, LlmBatchError(
                code=LLM_ERR_UNAVAILABLE,
                detail="Llamada a Gemini API agotó todos los reintentos permitidos",
                retryable=True,
            )

        finally:
            if should_close_client:
                await client.aclose()

    async def complete(
        self,
        user_prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
        response_mime_type: str | None = "application/json",
    ) -> tuple[str | None, LlmBatchError | None]:
        """Invocación genérica y unificada al modelo LLM (C-P1)."""
        if not self.api_key:
            logger.warning("Solicitud rechazada: LLM_API_KEY no configurada en el proveedor.")
            return None, LlmBatchError(
                code="MISSING_API_KEY",
                detail="LLM_API_KEY no configurada. No es posible invocar la API externa.",
                retryable=False,
            )

        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_prompt}],
                }
            ],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            },
        }

        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [{"text": system_instruction}]
            }

        if response_mime_type:
            payload["generationConfig"]["responseMimeType"] = response_mime_type

        url = f"{GEMINI_API_BASE}/{self.model}:generateContent"
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

        client = await self._get_client()
        should_close_client = self._external_client is None

        attempt = 0
        try:
            while attempt < self.max_retries:
                attempt += 1
                try:
                    logger.debug(
                        f"Invocando Gemini API complete (intento {attempt}/{self.max_retries})"
                    )
                    async with self._semaphore:
                        resp = await client.post(url, json=payload, headers=headers)

                    if resp.status_code == 200:
                        body: dict[str, Any] = resp.json()
                        candidates = body.get("candidates", [])
                        if not candidates:
                            return None, LlmBatchError(
                                code="EMPTY_RESPONSE",
                                detail="La API de Gemini devolvió una lista vacía de candidatos",
                                retryable=False,
                            )
                        parts = candidates[0].get("content", {}).get("parts", [])
                        raw_text = parts[0].get("text", "") if parts else ""
                        return raw_text, None

                    if resp.status_code == 429:
                        retry_after = resp.headers.get("Retry-After")
                        delay: float
                        if retry_after:
                            try:
                                delay = float(retry_after) if self.base_delay > 0 else 0.0
                            except ValueError:
                                delay = self._calculate_backoff(attempt)
                        else:
                            delay = self._calculate_backoff(attempt)

                        logger.warning(
                            f"Rate limit (429) de Gemini API. "
                            f"Esperando {delay:.1f}s antes de reintentar."
                        )
                        if attempt < self.max_retries:
                            await asyncio.sleep(delay)
                            continue
                        return None, LlmBatchError(
                            code="RATE_LIMITED",
                            detail=(
                                "Cuota o límite de tasa de Gemini API excedido tras agotar "
                                "reintentos"
                            ),
                            retryable=True,
                        )

                    if resp.status_code in (401, 403):
                        logger.error(
                            f"[INVALID_API_KEY] Clave de API rechazada (HTTP {resp.status_code})"
                        )
                        return None, LlmBatchError(
                            code="INVALID_API_KEY",
                            detail=f"Clave inválida o sin permisos (HTTP {resp.status_code})",
                            retryable=False,
                        )

                    if resp.status_code == 404:
                        logger.error(
                            f"[MODEL_NOT_FOUND] Modelo '{self.model}' no disponible (HTTP 404)"
                        )
                        return None, LlmBatchError(
                            code="MODEL_NOT_FOUND",
                            detail=(
                                f"Modelo '{self.model}' no encontrado o no disponible (HTTP 404)"
                            ),
                            retryable=False,
                        )

                    if 400 <= resp.status_code < 500:
                        logger.error(f"Error de cliente HTTP {resp.status_code} desde Gemini API")
                        return None, LlmBatchError(
                            code="CLIENT_ERROR",
                            detail=(
                                f"Error HTTP {resp.status_code} de la API (no reintentable)"
                            ),
                            retryable=False,
                        )

                    if resp.status_code >= 500:
                        delay = self._calculate_backoff(attempt)
                        logger.warning(
                            f"Fallo de servidor ({resp.status_code}) de Gemini API. "
                            f"Reintentando en {delay:.1f}s."
                        )
                        if attempt < self.max_retries:
                            await asyncio.sleep(delay)
                            continue
                        return None, LlmBatchError(
                            code=LLM_ERR_UNAVAILABLE,
                            detail=(
                                f"Servicio Gemini API no disponible (HTTP {resp.status_code}) "
                                "tras agotar reintentos"
                            ),
                            retryable=True,
                        )

                except httpx.TimeoutException as te:
                    delay = self._calculate_backoff(attempt)
                    logger.warning(
                        f"Timeout de red ({te}) al consultar Gemini API. "
                        f"Reintento {attempt}/{self.max_retries}."
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(delay)
                        continue
                    return None, LlmBatchError(
                        code=LLM_ERR_TIMEOUT,
                        detail="Timeout al conectar con la API de Gemini tras agotar reintentos",
                        retryable=True,
                    )

                except httpx.NetworkError as ne:
                    delay = self._calculate_backoff(attempt)
                    logger.warning(
                        f"Error de red ({ne}) al conectar con Gemini API. "
                        f"Reintento {attempt}/{self.max_retries}."
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(delay)
                        continue
                    return None, LlmBatchError(
                        code=LLM_ERR_UNAVAILABLE,
                        detail=(
                            "Fallo de conectividad de red con la API de Gemini tras agotar "
                            "reintentos"
                        ),
                        retryable=True,
                    )

            return None, LlmBatchError(
                code=LLM_ERR_UNAVAILABLE,
                detail="Llamada a Gemini API agotó todos los reintentos permitidos",
                retryable=True,
            )

        finally:
            if should_close_client:
                await client.aclose()


def resolve_provider_name(
    provider_name: str | None = None,
    api_key: str | None = None,
) -> str:
    """Resuelve el proveedor LLM: explícito por LLM_PROVIDER, o gemini si hay key, si no ollama."""
    explicit = (
        provider_name.strip().lower()
        if provider_name
        else os.getenv("LLM_PROVIDER", "").strip().lower()
    )
    if explicit:
        return explicit
    effective_key = api_key if api_key is not None else os.getenv("LLM_API_KEY")
    if effective_key and effective_key.strip():
        return "gemini"
    return DEFAULT_LLM_PROVIDER


def build_provider(
    provider_name: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    max_concurrency: int = DEFAULT_LLM_CONCURRENCY,
    base_url: str | None = None,
) -> LlmProvider:
    """Construye el proveedor LLM activo según configuración (F1/F2/F6)."""
    selected = resolve_provider_name(provider_name=provider_name, api_key=api_key)
    clean_model = model.strip() if model and model.strip() else None

    if selected == "gemini":
        return GeminiProvider(
            api_key=api_key,
            model=clean_model or DEFAULT_LLM_MODEL,
            max_concurrency=max_concurrency,
        )

    if selected == "ollama":
        return OllamaProvider(
            base_url=base_url or DEFAULT_OLLAMA_BASE_URL,
            model=clean_model or DEFAULT_OLLAMA_MODEL,
            max_concurrency=max_concurrency,
        )

    raise ValueError(f"Proveedor LLM no soportado: {selected}")
