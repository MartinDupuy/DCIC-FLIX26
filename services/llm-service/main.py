"""Servicio de inferencia y asignación semántica de ratings (llm-service)."""

import asyncio
import os
import urllib.parse
import urllib.request
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from auth import require_llm_token
from catalog_client import CatalogClient
from chat_orchestrator import ChatOrchestrator, ChatServiceError
from consumer import LlmConsumer
from fastapi import Depends, FastAPI, HTTPException, Response, status
from flix_common.contracts.chat import (
    ROUTE_CHAT,
    ChatErrorCode,
    ChatErrorResponse,
    ChatRequest,
    ChatResponse,
)
from flix_common.contracts.translation import (
    ROUTE_TRANSLATE,
    TranslateRequest,
    TranslateResponse,
    TranslationErrorCode,
    TranslationErrorResponse,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret
from model_manager import ModelManager
from provider import (
    LlmProvider,
    build_provider,
    resolve_provider_name,
)
from translator import TranslationServiceError, Translator

SERVICE_NAME = "llm-service"
RABBITMQ_USER = "llm_service"
SECRET_NAME = "llm_service_password"

logger = setup_logger(SERVICE_NAME)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "").strip().lower() or None
LLM_MODEL = os.getenv("LLM_MODEL", "").strip() or None
LLM_API_KEY = os.getenv("LLM_API_KEY")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://ollama:11434")
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "30s")
LLM_CONCURRENCY = max(1, int(os.getenv("LLM_CONCURRENCY", "4")))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Gestiona el ciclo de vida del microservicio y el consumidor en background."""
    api_key_clean = LLM_API_KEY.strip() if LLM_API_KEY else None
    resolved_provider = resolve_provider_name(provider_name=LLM_PROVIDER, api_key=api_key_clean)
    logger.info(
        f"Iniciando {SERVICE_NAME} con proveedor={resolved_provider}, "
        f"modelo={LLM_MODEL or 'auto'}"
    )

    # 1. Cargar contraseña de RabbitMQ y construir URL de conexión AMQP
    try:
        rabbit_pass = load_secret(SECRET_NAME)
    except FileNotFoundError:
        logger.warning(
            f"Secreto '{SECRET_NAME}' no encontrado. Se utilizará cadena vacía como fallback."
        )
        rabbit_pass = ""

    encoded_pass = urllib.parse.quote_plus(rabbit_pass)
    amqp_url = f"amqp://{RABBITMQ_USER}:{encoded_pass}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"

    # 2. Inicializar LlmProvider, ModelManager, Translator, ChatOrchestrator y LlmConsumer
    api_key_clean = LLM_API_KEY.strip() if LLM_API_KEY else None
    provider = build_provider(
        provider_name=LLM_PROVIDER,
        api_key=api_key_clean,
        model=LLM_MODEL,
        max_concurrency=LLM_CONCURRENCY,
        base_url=LLM_BASE_URL,
    )
    model_manager = ModelManager(
        provider_name=provider.provider_name,
        model=provider.model,
        base_url=LLM_BASE_URL,
        keep_alive=OLLAMA_KEEP_ALIVE,
    )
    translator = Translator(provider=provider)
    catalog_client = CatalogClient()
    chat_orchestrator = ChatOrchestrator(
        provider=provider,
        catalog_client=catalog_client,
    )
    consumer_prefetch = 1 if provider.provider_name == "ollama" else LLM_CONCURRENCY
    consumer = LlmConsumer(
        connection_url=amqp_url,
        provider=provider,
        prefetch_count=consumer_prefetch,
        ready_event=model_manager.ready_event,
        readiness_error_getter=lambda: model_manager.error,
    )

    app.state.consumer = consumer
    app.state.provider = provider
    app.state.model_manager = model_manager
    app.state.translator = translator
    app.state.catalog_client = catalog_client
    app.state.chat_orchestrator = chat_orchestrator

    # 3. Lanzar preparación del modelo y consumidor asíncrono en segundo plano
    model_task = asyncio.create_task(model_manager.ensure_ready())
    consumer_task = asyncio.create_task(consumer.run())
    app.state.model_task = model_task
    app.state.consumer_task = consumer_task
    logger.info("Consumidor asíncrono lanzado exitosamente en lifespan.")

    try:
        yield
    finally:
        logger.info("Deteniendo consumidor asíncrono...")
        consumer.stop()
        for bg_task in (consumer_task, model_task):
            if not bg_task.done():
                bg_task.cancel()
        await asyncio.gather(consumer_task, model_task, return_exceptions=True)
        await consumer.close()
        logger.info(f"{SERVICE_NAME} apagado ordenadamente.")


app = FastAPI(title="LLM-Service", version="0.1.0", lifespan=lifespan)


def check_egress() -> dict[str, Any]:
    """Verifica conectividad egress sin fallar fatalmente si la red está offline."""
    test_url = "https://www.google.com"
    try:
        req = urllib.request.Request(test_url, headers={"User-Agent": "dcic-flix-healthcheck"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            if resp.status in (200, 301, 302):
                return {"status": "connected", "target": test_url}
        return {"status": "connected", "target": test_url}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        logger.warning(f"Verificación de egress falló: {e}")
        return {"status": "disconnected", "error": str(e)}


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    consumer: LlmConsumer | None = getattr(app.state, "consumer", None)
    consumer_task: asyncio.Task[Any] | None = getattr(app.state, "consumer_task", None)
    provider_obj: LlmProvider | None = getattr(app.state, "provider", None)
    api_key_set = bool(LLM_API_KEY and LLM_API_KEY.strip())
    provider_name = (
        provider_obj.provider_name
        if provider_obj
        else resolve_provider_name(provider_name=LLM_PROVIDER, api_key=LLM_API_KEY)
    )
    model_name = provider_obj.model if provider_obj else (LLM_MODEL or "auto")

    is_rabbit_connected = consumer is not None and consumer.is_connected
    is_task_running = consumer_task is not None and not consumer_task.done()
    egress_status = check_egress()

    rabbit_details = {
        "status": "connected" if is_rabbit_connected else "disconnected",
        "user": RABBITMQ_USER,
        "consumer_task_running": is_task_running,
    }

    # El servicio es saludable si RabbitMQ y la tarea del consumidor están activos
    is_healthy = is_rabbit_connected and is_task_running
    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY

    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    model_manager: ModelManager | None = getattr(app.state, "model_manager", None)
    model_details = (
        model_manager.status_details()
        if model_manager is not None
        else {
            "model_ready": True,
            "model_stage": "ready",
            "download_progress": 100.0,
            "model_error": None,
        }
    )

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "rabbitmq": rabbit_details,
            "egress": egress_status,
            "api_key_configured": api_key_set,
            "provider": provider_name,
            "model": model_name,
            **model_details,
        },
    )


@app.get("/")
def root() -> dict[str, str]:
    return {"service": SERVICE_NAME, "status": "running"}


@app.post(
    ROUTE_TRANSLATE,
    response_model=TranslateResponse,
    responses={
        401: {"model": TranslationErrorResponse},
        429: {"model": TranslationErrorResponse},
        502: {"model": TranslationErrorResponse},
        503: {"model": TranslationErrorResponse},
    },
)
async def translate(
    request: TranslateRequest,
    caller: str = Depends(require_llm_token),
) -> TranslateResponse:
    """Endpoint interno de traducción multilingüe protegido por token de servicio (E6a)."""
    current_key = os.getenv("LLM_API_KEY")
    if current_key is None:
        current_key = LLM_API_KEY or ""
    api_key_set = bool(current_key and current_key.strip())
    active_provider_name = resolve_provider_name(provider_name=LLM_PROVIDER, api_key=current_key)
    if active_provider_name == "gemini" and not api_key_set:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": TranslationErrorCode.LLM_NOT_CONFIGURED.value,
                "detail": (
                    "LLM_API_KEY no configurada. "
                    "La funcionalidad de traducción está deshabilitada."
                ),
            },
        )

    translator: Translator | None = getattr(app.state, "translator", None)
    if translator is None:
        provider: LlmProvider | None = getattr(app.state, "provider", None)
        if provider is None:
            api_key_clean = LLM_API_KEY.strip() if LLM_API_KEY else None
            provider = build_provider(
                provider_name=LLM_PROVIDER,
                api_key=api_key_clean,
                model=LLM_MODEL,
            )
            app.state.provider = provider
        translator = Translator(provider=provider)
        app.state.translator = translator

    try:
        return await translator.translate(request)
    except TranslationServiceError as tse:
        headers = {}
        if tse.retry_after:
            headers["Retry-After"] = str(tse.retry_after)
        raise HTTPException(
            status_code=tse.status_code,
            detail={"error": tse.code.value, "detail": tse.detail},
            headers=headers or None,
        )


@app.post(
    ROUTE_CHAT,
    response_model=ChatResponse,
    responses={
        401: {"model": ChatErrorResponse},
        429: {"model": ChatErrorResponse},
        502: {"model": ChatErrorResponse},
        503: {"model": ChatErrorResponse},
    },
)
async def chat(
    request: ChatRequest,
    caller: str = Depends(require_llm_token),
) -> ChatResponse:
    """Endpoint interno del asistente conversacional cinéfilo protegido por token (E6b)."""
    current_key = os.getenv("LLM_API_KEY")
    if current_key is None:
        current_key = LLM_API_KEY or ""
    api_key_set = bool(current_key and current_key.strip())
    active_provider_name = resolve_provider_name(provider_name=LLM_PROVIDER, api_key=current_key)
    if active_provider_name == "gemini" and not api_key_set:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": ChatErrorCode.LLM_NOT_CONFIGURED.value,
                "detail": (
                    "LLM_API_KEY no configurada. "
                    "El asistente conversacional está deshabilitado."
                ),
            },
        )

    orchestrator: ChatOrchestrator | None = getattr(app.state, "chat_orchestrator", None)
    if orchestrator is None:
        provider: LlmProvider | None = getattr(app.state, "provider", None)
        if provider is None:
            api_key_clean = LLM_API_KEY.strip() if LLM_API_KEY else None
            provider = build_provider(
                provider_name=LLM_PROVIDER,
                api_key=api_key_clean,
                model=LLM_MODEL,
            )
            app.state.provider = provider
        catalog_client: CatalogClient | None = getattr(app.state, "catalog_client", None)
        if catalog_client is None:
            catalog_client = CatalogClient()
            app.state.catalog_client = catalog_client
        orchestrator = ChatOrchestrator(
            provider=provider,
            catalog_client=catalog_client,
        )
        app.state.chat_orchestrator = orchestrator

    try:
        return await orchestrator.handle_chat(request)
    except ChatServiceError as cse:
        headers = {}
        if cse.retry_after:
            headers["Retry-After"] = str(cse.retry_after)
        raise HTTPException(
            status_code=cse.status_code,
            detail={"error": cse.code.value, "detail": cse.detail},
            headers=headers or None,
        )

