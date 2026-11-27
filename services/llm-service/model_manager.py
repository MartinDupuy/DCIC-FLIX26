"""Gestor en segundo plano de descarga, verificación y readiness del modelo Ollama (F5)."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx
from flix_common.logger import setup_logger

logger = setup_logger("model-manager")

DEFAULT_PULL_TIMEOUT_SEC = float(os.getenv("LLM_MODEL_PULL_TIMEOUT_SEC", "600"))


class ModelManager:
    """Administra el ciclo de vida del modelo local en Ollama sin bloquear /health."""

    def __init__(
        self,
        provider_name: str,
        model: str,
        base_url: str = "http://ollama:11434",
        keep_alive: str = "30s",
        pull_timeout: float = DEFAULT_PULL_TIMEOUT_SEC,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.keep_alive = keep_alive
        self.pull_timeout = pull_timeout
        self._external_client = client

        self.ready_event = asyncio.Event()
        self.model_ready = provider_name != "ollama"
        self.stage = "ready" if self.model_ready else "checking"
        self.download_progress: float | None = 100.0 if self.model_ready else 0.0
        self.error: str | None = None

        if self.model_ready:
            self.ready_event.set()

    def status_details(self) -> dict[str, Any]:
        """Devuelve el estado estructurado para exponer en /health."""
        return {
            "model_ready": self.model_ready,
            "model_stage": self.stage,
            "download_progress": self.download_progress,
            "model_error": self.error,
        }

    async def _get_client(self, timeout: float) -> httpx.AsyncClient:
        if self._external_client is not None:
            return self._external_client
        return httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0))

    async def _has_local_model(self, client: httpx.AsyncClient) -> bool:
        resp = await client.get(f"{self.base_url}/api/tags")
        resp.raise_for_status()
        data = resp.json()
        models = data.get("models", []) if isinstance(data, dict) else []
        target = self.model.strip()
        target_with_latest = target if ":" in target else f"{target}:latest"
        for entry in models:
            name = str(entry.get("name") or entry.get("model") or "").strip()
            if name in {target, target_with_latest}:
                return True
        return False

    async def _pull_model(self, client: httpx.AsyncClient) -> None:
        self.stage = "downloading"
        self.download_progress = 0.0
        logger.info(f"Descargando modelo Ollama '{self.model}' desde {self.base_url}...")

        async with client.stream(
            "POST",
            f"{self.base_url}/api/pull",
            json={"name": self.model, "stream": True},
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise RuntimeError(str(event["error"]))
                total = event.get("total")
                completed = event.get("completed")
                if isinstance(total, (int, float)) and total > 0 and isinstance(
                    completed, (int, float)
                ):
                    pct = min(100.0, round((completed / total) * 100.0, 1))
                    self.download_progress = pct
                if event.get("status") == "success":
                    self.download_progress = 100.0

    async def _verify_inference(self, client: httpx.AsyncClient) -> None:
        self.stage = "verifying"
        resp = await client.post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": [{"role": "user", "content": "Responde OK"}],
                "stream": False,
                "options": {"temperature": 0.0, "num_predict": 8},
                "keep_alive": self.keep_alive,
            },
        )
        resp.raise_for_status()

    async def ensure_ready(self) -> None:
        """Verifica/descarga el modelo en segundo plano y libera ready_event al terminar."""
        if self.provider_name != "ollama":
            self.model_ready = True
            self.stage = "ready"
            self.download_progress = 100.0
            self.ready_event.set()
            return

        client = await self._get_client(timeout=self.pull_timeout)
        should_close = self._external_client is None
        try:
            exists = await self._has_local_model(client)
            if not exists:
                await asyncio.wait_for(self._pull_model(client), timeout=self.pull_timeout)
            else:
                self.download_progress = 100.0
                logger.info(f"Modelo Ollama '{self.model}' ya presente en volumen local.")

            await asyncio.wait_for(self._verify_inference(client), timeout=120.0)
            self.model_ready = True
            self.stage = "ready"
            self.download_progress = 100.0
            self.error = None
            logger.info(f"Modelo Ollama '{self.model}' listo para inferencia.")
        except Exception as exc:
            self.model_ready = False
            self.stage = "failed"
            self.error = f"Error preparando modelo '{self.model}': {exc}"
            logger.error(self.error)
        finally:
            self.ready_event.set()
            if should_close:
                await client.aclose()
