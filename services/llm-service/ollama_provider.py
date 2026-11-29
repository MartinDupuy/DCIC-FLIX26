"""Módulo para integración asíncrona con el servidor local Ollama."""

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
from parser import parse_imputation_response
from prompt import get_ollama_chat_payload

logger = setup_logger("ollama-provider")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

DEFAULT_OLLAMA_BASE_URL = "http://ollama:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:1.5b"
DEFAULT_OLLAMA_KEEP_ALIVE = "30s"
DEFAULT_OLLAMA_CHAT_KEEP_ALIVE = os.getenv("OLLAMA_CHAT_KEEP_ALIVE", "5m")
DEFAULT_LLM_CONCURRENCY = max(1, int(os.getenv("LLM_CONCURRENCY", "4")))


class OllamaProvider:
    """Cliente asíncrono para Ollama (/api/chat) con salida estructurada y errores tipificados."""

    provider_name = "ollama"

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        client: httpx.AsyncClient | None = None,
        timeout: float = 120.0,
        connect_timeout: float = 10.0,
        max_retries: int = 2,
        base_delay: float = 1.0,
        max_concurrency: int = DEFAULT_LLM_CONCURRENCY,
        keep_alive: str | None = None,
    ) -> None:
        raw_url = (base_url or os.getenv("LLM_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).strip()
        self.base_url = raw_url.rstrip("/")
        chosen_model = (model or os.getenv("LLM_MODEL") or DEFAULT_OLLAMA_MODEL).strip()
        self.model = chosen_model or DEFAULT_OLLAMA_MODEL
        self._external_client = client
        self.timeout = httpx.Timeout(timeout, connect=connect_timeout)
        self.max_retries = max(1, max_retries)
        self.base_delay = base_delay
        self.max_concurrency = max(1, max_concurrency)
        self._semaphore = asyncio.Semaphore(self.max_concurrency)
        self.keep_alive = (
            keep_alive or os.getenv("OLLAMA_KEEP_ALIVE") or DEFAULT_OLLAMA_KEEP_ALIVE
        ).strip()

    def _calculate_backoff(self, attempt: int) -> float:
        if self.base_delay <= 0:
            return 0.0
        return (self.base_delay**attempt) + random.uniform(0.05, 0.25)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._external_client is not None:
            return self._external_client
        return httpx.AsyncClient(timeout=self.timeout)

    @staticmethod
    def _calculate_max_tokens(batch_size: int) -> int:
        return max(512, min(4096, batch_size * 120 + 256))

    async def _post_chat(
        self,
        payload: dict[str, Any],
        context_label: str,
    ) -> tuple[dict[str, Any] | None, LlmBatchError | None]:
        url = f"{self.base_url}/api/chat"
        client = await self._get_client()
        should_close_client = self._external_client is None
        attempt = 0

        try:
            while attempt < self.max_retries:
                attempt += 1
                try:
                    logger.debug(
                        f"Invocando Ollama ({self.model}) para {context_label} "
                        f"(intento {attempt}/{self.max_retries})"
                    )
                    async with self._semaphore:
                        resp = await client.post(url, json=payload)

                    if resp.status_code == 200:
                        return resp.json(), None

                    if resp.status_code == 404:
                        return None, LlmBatchError(
                            code="MODEL_NOT_FOUND",
                            detail=(
                                f"Modelo '{self.model}' no disponible en Ollama ({self.base_url})"
                            ),
                            retryable=False,
                        )

                    if resp.status_code >= 500:
                        logger.warning(
                            f"Error {resp.status_code} de Ollama en {context_label}. Reintentando."
                        )
                        if attempt < self.max_retries:
                            await asyncio.sleep(self._calculate_backoff(attempt))
                            continue
                        return None, LlmBatchError(
                            code=LLM_ERR_UNAVAILABLE,
                            detail=f"Ollama devolvió error HTTP {resp.status_code}",
                            retryable=True,
                        )

                    return None, LlmBatchError(
                        code="PROVIDER_ERROR",
                        detail=f"Ollama rechazó la solicitud con HTTP {resp.status_code}",
                        retryable=False,
                    )

                except httpx.TimeoutException:
                    logger.warning(
                        f"Timeout invocando Ollama en {context_label} "
                        f"(intento {attempt}/{self.max_retries})"
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(self._calculate_backoff(attempt))
                        continue
                    return None, LlmBatchError(
                        code=LLM_ERR_TIMEOUT,
                        detail=f"Timeout esperando respuesta de Ollama ({self.model})",
                        retryable=True,
                    )

                except httpx.RequestError as exc:
                    logger.warning(
                        f"Error de red conectando a Ollama ({self.base_url}): {exc}"
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(self._calculate_backoff(attempt))
                        continue
                    return None, LlmBatchError(
                        code=LLM_ERR_UNAVAILABLE,
                        detail=f"No se pudo conectar con Ollama en {self.base_url}",
                        retryable=True,
                    )

            return None, LlmBatchError(
                code=LLM_ERR_UNAVAILABLE,
                detail="Ollama agotó los reintentos permitidos",
                retryable=True,
            )
        finally:
            if should_close_client:
                await client.aclose()

    async def generate_ratings(
        self,
        reviews: list[ReviewForImputation],
        batch_id: str,
    ) -> tuple[LlmImputationResponsePayload | None, LlmBatchError | None]:
        """Imputa calificaciones 1..5 y justificaciones usando salida estructurada de Ollama."""
        if not reviews:
            return LlmImputationResponsePayload(batch_id=batch_id, results=[], failed=[]), None

        max_tokens = self._calculate_max_tokens(len(reviews))
        payload = get_ollama_chat_payload(
            reviews=reviews,
            model=self.model,
            max_output_tokens=max_tokens,
            keep_alive=self.keep_alive,
        )
        body, err = await self._post_chat(payload, context_label=f"lote {batch_id}")
        if err is not None or body is None:
            return None, err

        raw_text = str(body.get("message", {}).get("content", "") or "")
        return parse_imputation_response(raw_text, reviews, batch_id), None

    async def complete(
        self,
        user_prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
        response_mime_type: str | None = "application/json",
    ) -> tuple[str | None, LlmBatchError | None]:
        """Ejecuta una generación genérica (traducción o chat) contra Ollama /api/chat."""
        messages: list[dict[str, str]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": user_prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_output_tokens,
            },
            "keep_alive": DEFAULT_OLLAMA_CHAT_KEEP_ALIVE,
        }
        if response_mime_type == "application/json":
            payload["format"] = "json"

        body, err = await self._post_chat(payload, context_label="complete")
        if err is not None or body is None:
            return None, err

        raw_text = str(body.get("message", {}).get("content", "") or "")
        if not raw_text.strip():
            return None, LlmBatchError(
                code="EMPTY_RESPONSE",
                detail="Ollama devolvió una respuesta vacía",
                retryable=False,
            )
        return raw_text, None
