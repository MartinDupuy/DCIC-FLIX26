"""Orquestador lineal de 3 pasos para el asistente conversacional cinéfilo (E6b-P1 a E6b-P12)."""

import asyncio
import time
from collections import deque

from catalog_client import CatalogClient, CatalogClientError
from chat_generator_prompt import (
    SYSTEM_GENERATOR_INSTRUCTION,
    build_generator_prompt,
    parse_generator_response,
)
from flix_common.contracts.chat import (
    CHAT_RATE_LIMIT_PER_MINUTE,
    MAX_CANDIDATES_CONTEXT,
    MAX_OUTPUT_TOKENS,
    ChatErrorCode,
    ChatIntent,
    ChatMessage,
    ChatPick,
    ChatRequest,
    ChatResponse,
    ChatRole,
)
from flix_common.contracts.data_reader import CatalogCandidate
from flix_common.logger import setup_logger
from planner_prompt import (
    SYSTEM_PLANNER_INSTRUCTION,
    build_planner_prompt,
    parse_planner_response,
)
from provider import LlmProvider

logger = setup_logger("chat-orchestrator")

DEFAULT_CHAT_CONCURRENCY = 4


class ChatServiceError(Exception):
    """Excepción específica para errores operacionales del servicio de chat."""

    def __init__(
        self,
        code: ChatErrorCode,
        detail: str,
        status_code: int,
        retry_after: int | None = None,
    ):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code
        self.retry_after = retry_after


class ChatRateLimiter:
    """Rate limiter en memoria de ventana deslizante por minuto (E6b-P6)."""

    def __init__(
        self,
        max_requests: int = CHAT_RATE_LIMIT_PER_MINUTE,
        window_seconds: float = 60.0,
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> tuple[bool, int | None]:
        async with self._lock:
            now = time.time()
            cutoff = now - self.window_seconds
            while self.requests and self.requests[0] < cutoff:
                self.requests.popleft()

            if len(self.requests) >= self.max_requests:
                oldest = self.requests[0]
                retry_after = max(1, int(oldest + self.window_seconds - now))
                return False, retry_after

            self.requests.append(now)
            return True, None


class ChatOrchestrator:
    """Orquestador lineal de 3 pasos: planificador, catálogo y generador."""

    def __init__(
        self,
        provider: LlmProvider,
        catalog_client: CatalogClient,
        max_concurrency: int = DEFAULT_CHAT_CONCURRENCY,
        rate_limiter: ChatRateLimiter | None = None,
    ):
        self.provider = provider
        self.catalog_client = catalog_client
        self.max_concurrency = max_concurrency
        self.rate_limiter = rate_limiter or ChatRateLimiter()
        self._semaphore: asyncio.Semaphore | None = None

    def _get_semaphore(self) -> asyncio.Semaphore:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        sem_loop = getattr(self._semaphore, "_loop", None)
        need_new = (
            self._semaphore is None
            or (loop is not None and sem_loop is not None and sem_loop is not loop)
        )
        if need_new:
            self._semaphore = asyncio.Semaphore(self.max_concurrency)
        return self._semaphore

    @staticmethod
    def _get_last_user_message(messages: list[ChatMessage]) -> str:
        for msg in reversed(messages):
            if msg.role == ChatRole.USER:
                return msg.content
        return ""

    async def handle_chat(self, request: ChatRequest) -> ChatResponse:
        """Ejecuta el pipeline de 3 pasos según las decisiones E6b-P1 a P12."""
        # Control de tasa local (E6b-P6)
        allowed, retry_after = await self.rate_limiter.acquire()
        if not allowed:
            raise ChatServiceError(
                code=ChatErrorCode.PROVIDER_RATE_LIMITED,
                detail="Límite de solicitudes del asistente alcanzado. Intente en unos segundos.",
                status_code=429,
                retry_after=retry_after,
            )

        semaphore = self._get_semaphore()
        async with semaphore:
            last_user_text = self._get_last_user_message(request.messages)

            # -------------------------------------------------------------
            # PASO 1: Planificación (E6b-P1)
            # -------------------------------------------------------------
            recent_messages = request.messages[-4:]
            planner_prompt = build_planner_prompt(recent_messages, request.user_name)
            raw_plan_text, err_plan = await self.provider.complete(
                user_prompt=planner_prompt,
                system_instruction=SYSTEM_PLANNER_INSTRUCTION,
                temperature=0.1,
                max_output_tokens=180,
                response_mime_type="application/json",
            )

            if err_plan:
                if err_plan.code == "MISSING_API_KEY":
                    raise ChatServiceError(
                        code=ChatErrorCode.LLM_NOT_CONFIGURED,
                        detail="LLM no configurado en el servidor.",
                        status_code=503,
                    )
                if err_plan.retryable:
                    raise ChatServiceError(
                        code=ChatErrorCode.PROVIDER_UNAVAILABLE,
                        detail=f"Proveedor LLM no disponible: {err_plan.detail}",
                        status_code=503,
                    )
                raise ChatServiceError(
                    code=ChatErrorCode.INVALID_OUTPUT,
                    detail=f"Fallo en planificador LLM: {err_plan.detail}",
                    status_code=502,
                )

            plan = parse_planner_response(raw_plan_text, last_user_text)

            movie_cues = (
                "pelicul",
                "películ",
                "peli",
                "recomend",
                "cine",
                "film",
                "movie",
                "comedia",
                "terror",
                "drama",
                "acción",
                "accion",
                "ciencia ficc",
                "suspenso",
                "thriller",
                "animaci",
            )
            if plan.intent == ChatIntent.OTHER and any(
                cue in last_user_text.lower() for cue in movie_cues
            ):
                plan.intent = ChatIntent.RECOMMEND

            # Ajuste E6b-P1: si intent == other, responder directamente sin consultar catálogo
            if plan.intent == ChatIntent.OTHER:
                direct_text = plan.direct_reply or (
                    "¡Hola! Soy tu asistente cinéfilo de DCIC-Flix26. "
                    "¿En qué película o recomendación te gustaría que te ayude?"
                )
                return ChatResponse(reply=direct_text, picks=[])

            # -------------------------------------------------------------
            # PASO 2: Recuperación de candidatos (E6b-P1, E6b-P4)
            # -------------------------------------------------------------
            retrieved_candidates: list[CatalogCandidate] = []
            seen_ids: set[str] = set()

            # A. Búsqueda por títulos específicos identificados en la consulta
            for title in plan.titles:
                try:
                    title_results = await self.catalog_client.get_candidates(
                        title_search=title, limit=10
                    )
                    for c in title_results:
                        if c.id not in seen_ids:
                            seen_ids.add(c.id)
                            retrieved_candidates.append(c)
                except CatalogClientError as cce:
                    logger.warning(f"Error recuperando candidatos para título '{title}': {cce}")

            # B. Búsqueda por género, años y calificación (omitir si compare busca títulos exactos)
            primary_genre = plan.genres[0] if plan.genres else None
            skip_broad_search = (
                plan.intent == ChatIntent.COMPARE
                and bool(plan.titles)
                and primary_genre is None
            )
            if not skip_broad_search:
                try:
                    cat_results = await self.catalog_client.get_candidates(
                        genre=primary_genre,
                        year_from=plan.year_from,
                        year_to=plan.year_to,
                        min_rating=plan.min_rating,
                        sort_by=(
                            plan.sort_by
                            if plan.sort_by in ("imdb_rating", "popularity")
                            else "imdb_rating"
                        ),
                        limit=12,
                    )
                    for c in cat_results:
                        if c.id not in seen_ids:
                            seen_ids.add(c.id)
                            retrieved_candidates.append(c)
                except CatalogClientError as cce:
                    logger.error(f"Fallo consultando catalog-service en paso 2: {cce}")
                    raise ChatServiceError(
                        code=ChatErrorCode.PROVIDER_UNAVAILABLE,
                        detail="No se pudo consultar el catálogo de películas en este momento.",
                        status_code=cce.status_code,
                    ) from cce

            # Acotar contexto a máx. 6 candidatos para mantener latencia baja y evitar truncado
            context_limit = min(6, MAX_CANDIDATES_CONTEXT)
            prioritized_candidates = retrieved_candidates[:context_limit]

            # -------------------------------------------------------------
            # PASO 3: Generación conversacional y validación anti-alucinaciones (E6b-P2, P5)
            # -------------------------------------------------------------
            pref_lang = request.preferred_language or "es"
            generator_prompt = build_generator_prompt(
                messages=recent_messages,
                candidates=prioritized_candidates,
                user_name=request.user_name,
                preferred_language=pref_lang,
            )

            raw_gen_text, err_gen = await self.provider.complete(
                user_prompt=generator_prompt,
                system_instruction=SYSTEM_GENERATOR_INSTRUCTION,
                temperature=0.3,
                max_output_tokens=MAX_OUTPUT_TOKENS,
                response_mime_type="application/json",
            )

            if err_gen:
                if err_gen.retryable:
                    raise ChatServiceError(
                        code=ChatErrorCode.PROVIDER_UNAVAILABLE,
                        detail=f"Fallo temporal del proveedor en generación: {err_gen.detail}",
                        status_code=503,
                    )
                raise ChatServiceError(
                    code=ChatErrorCode.INVALID_OUTPUT,
                    detail=f"Error en respuesta generada: {err_gen.detail}",
                    status_code=502,
                )

            # Validación determinística estricta de picks (E6b-P5)
            response = parse_generator_response(raw_gen_text, prioritized_candidates)
            if (
                not response.picks
                and plan.intent == ChatIntent.RECOMMEND
                and prioritized_candidates
            ):
                fallback_picks: list[ChatPick] = []
                for cand in prioritized_candidates[:3]:
                    genres_txt = ", ".join(cand.genres[:3]) if cand.genres else "el catálogo"
                    rating_txt = (
                        f" (IMDb {cand.imdb_rating:.1f})" if cand.imdb_rating is not None else ""
                    )
                    fallback_picks.append(
                        ChatPick(
                            movie_id=cand.id,
                            title=cand.title,
                            year=cand.year,
                            justification=f"Destacada de {genres_txt}{rating_txt}.",
                            poster=cand.poster,
                        )
                    )
                response = ChatResponse(reply=response.reply, picks=fallback_picks)
            return response
