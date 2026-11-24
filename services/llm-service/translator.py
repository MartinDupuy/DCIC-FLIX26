"""Módulo de servicio y orquestación de traducción (E6a-P2, P3, P5, P6, P7, P9)."""

import asyncio

from cache import TranslationCache
from flix_common.contracts.translation import (
    LLM_BATCH_MAX_CHARS,
    LLM_BATCH_MAX_ITEMS,
    TranslateItem,
    TranslateItemResult,
    TranslateRequest,
    TranslateResponse,
    TranslationErrorCode,
    TranslationItemStatus,
)
from flix_common.logger import setup_logger
from provider import GeminiProvider
from translation_prompt import (
    PROMPT_VERSION,
    build_retry_prompt,
    build_translation_system_prompt,
    build_translation_user_prompt,
    check_protected_terms,
    parse_translation_json,
)

logger = setup_logger("translator")

DEFAULT_TRANSLATION_CONCURRENCY = 5


class TranslationServiceError(Exception):
    """Excepción específica para errores operacionales del servicio de traducción."""

    def __init__(
        self,
        code: TranslationErrorCode,
        detail: str,
        status_code: int,
        retry_after: int | None = None,
    ):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code
        self.retry_after = retry_after


class Translator:
    """Orquestador de traducción por lotes con caché LRU, reintentos y validaciones."""

    def __init__(
        self,
        provider: GeminiProvider,
        cache: TranslationCache | None = None,
        max_concurrency: int = DEFAULT_TRANSLATION_CONCURRENCY,
    ):
        self.provider = provider
        self.cache = cache or TranslationCache()
        self.max_concurrency = max_concurrency
        self._semaphore: asyncio.Semaphore | None = None

    def _get_semaphore(self) -> asyncio.Semaphore:
        """Obtiene o inicializa el semáforo en el event loop activo."""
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
    def _create_batches(items: list[TranslateItem]) -> list[list[TranslateItem]]:
        """Agrupa ítems en lotes respetando máx. 12 ítems y 6000 chars (E6a-P2)."""
        batches: list[list[TranslateItem]] = []
        current_batch: list[TranslateItem] = []
        current_chars = 0

        for item in items:
            item_len = len(item.text)
            # Si agregar el ítem excede cualquiera de los dos límites, cerrar el lote actual
            if current_batch and (
                len(current_batch) >= LLM_BATCH_MAX_ITEMS
                or (current_chars + item_len) > LLM_BATCH_MAX_CHARS
            ):
                batches.append(current_batch)
                current_batch = []
                current_chars = 0

            current_batch.append(item)
            current_chars += item_len

        if current_batch:
            batches.append(current_batch)

        return batches

    @staticmethod
    def _estimate_max_tokens(total_chars: int) -> int:
        """Estima los tokens de salida con margen de expansión de idioma (E6a-P9)."""
        # ~1 token cada 3-4 caracteres; con margen de expansión de 1.5x
        estimated = int((total_chars / 3.0) * 1.5) + 256
        return max(512, min(4096, estimated))

    async def translate(self, request: TranslateRequest) -> TranslateResponse:
        """Procesa una solicitud completa de traducción combinando caché y llamadas por lotes."""
        target_lang = request.target_lang.value
        protected_terms = request.protected_terms

        # 1. Si target_lang es inglés y el contenido ya es inglés (E6a-P1), o items vacíos
        # (TranslateRequest ya exige min 1)
        results_by_id: dict[str, TranslateItemResult] = {}
        uncached_items: list[TranslateItem] = []

        # 2. Consultar caché LRU (E6a-P3)
        for item in request.items:
            cache_key = TranslationCache.compute_key(target_lang, item.text, PROMPT_VERSION)
            cached_text = self.cache.get(cache_key)
            if cached_text is not None:
                results_by_id[item.id] = TranslateItemResult(
                    id=item.id,
                    text=cached_text,
                    status=TranslationItemStatus.OK,
                )
            else:
                uncached_items.append(item)

        # Si todos los ítems estaban en caché, retornar de inmediato
        if not uncached_items:
            ordered_results = [results_by_id[item.id] for item in request.items]
            return TranslateResponse(items=ordered_results)

        # 3. Agrupar ítems no cacheados en lotes (E6a-P2)
        batches = self._create_batches(uncached_items)

        # 4. Procesar cada lote bajo el semáforo de concurrencia (C-P3)
        system_prompt = build_translation_system_prompt(target_lang, protected_terms)

        for batch in batches:
            async with self._get_semaphore():
                await self._process_batch(
                    batch=batch,
                    target_lang=target_lang,
                    system_prompt=system_prompt,
                    protected_terms=protected_terms,
                    results_by_id=results_by_id,
                )

        # 5. Construir respuesta final preservando el orden original exacto de la petición
        final_items = [results_by_id[item.id] for item in request.items]
        return TranslateResponse(items=final_items)

    async def _process_batch(
        self,
        batch: list[TranslateItem],
        target_lang: str,
        system_prompt: str,
        protected_terms: list[str],
        results_by_id: dict[str, TranslateItemResult],
    ) -> None:
        """Ejecuta la llamada para un lote individual con manejo de errores y reintentos."""
        user_prompt = build_translation_user_prompt(batch)
        total_chars = sum(len(it.text) for it in batch)
        max_tokens = self._estimate_max_tokens(total_chars)

        raw_text, error = await self.provider.complete(
            user_prompt=user_prompt,
            system_instruction=system_prompt,
            temperature=0.2,  # E6a-P9
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
        )

        # Mapeo de errores globales del proveedor (C-P4)
        if error is not None:
            if error.code == "MISSING_API_KEY":
                raise TranslationServiceError(
                    code=TranslationErrorCode.LLM_NOT_CONFIGURED,
                    detail="LLM_API_KEY no configurada en llm-service",
                    status_code=503,
                )
            if error.code == "RATE_LIMITED":
                raise TranslationServiceError(
                    code=TranslationErrorCode.PROVIDER_RATE_LIMITED,
                    detail="Límite de tasa del proveedor LLM alcanzado",
                    status_code=429,
                    retry_after=5,
                )
            raise TranslationServiceError(
                code=TranslationErrorCode.PROVIDER_UNAVAILABLE,
                detail=f"Proveedor LLM no disponible: {error.detail}",
                status_code=503,
            )

        # Parseo de salida JSON
        translations_data = parse_translation_json(raw_text or "")
        translations_map: dict[str, str] = {
            str(t.get("id")): str(t.get("text", "")).strip()
            for t in translations_data
            if isinstance(t, dict) and "id" in t
        }

        # Procesar y validar cada ítem del lote
        items_needing_retry: list[tuple[TranslateItem, list[str]]] = []

        for item in batch:
            translated_text = translations_map.get(item.id)

            # Si el ítem no vino en la respuesta JSON o vino vacío, marcar fallido inmediatamente
            if not translated_text:
                results_by_id[item.id] = TranslateItemResult(
                    id=item.id,
                    text=item.text,
                    status=TranslationItemStatus.FAILED,
                )
                continue

            # Verificación de términos protegidos (E6a-P6)
            missing = check_protected_terms(item.text, translated_text, protected_terms)
            if missing:
                # Requiere reintento reforzado único
                items_needing_retry.append((item, missing))
            else:
                # Éxito: guardar en caché y registrar
                cache_key = TranslationCache.compute_key(target_lang, item.text, PROMPT_VERSION)
                self.cache.set(cache_key, translated_text)
                results_by_id[item.id] = TranslateItemResult(
                    id=item.id,
                    text=translated_text,
                    status=TranslationItemStatus.OK,
                )

        # Reintento reforzado único para ítems que perdieron términos protegidos (E6a-P6)
        for item, missing_terms in items_needing_retry:
            await self._retry_single_item(
                item=item,
                target_lang=target_lang,
                missing_terms=missing_terms,
                protected_terms=protected_terms,
                results_by_id=results_by_id,
            )

    async def _retry_single_item(
        self,
        item: TranslateItem,
        target_lang: str,
        missing_terms: list[str],
        protected_terms: list[str],
        results_by_id: dict[str, TranslateItemResult],
    ) -> None:
        """Reintenta un ítem individual con prompt reforzado (E6a-P6)."""
        retry_sys_prompt, retry_user_prompt = build_retry_prompt(item, target_lang, missing_terms)
        max_tokens = self._estimate_max_tokens(len(item.text))

        raw_text, error = await self.provider.complete(
            user_prompt=retry_user_prompt,
            system_instruction=retry_sys_prompt,
            temperature=0.1,  # Temperatura aún más determinística en reintento
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
        )

        if error is None and raw_text:
            data = parse_translation_json(raw_text)
            trans_map = {
                str(t.get("id")): str(t.get("text", "")).strip()
                for t in data
                if isinstance(t, dict) and "id" in t
            }
            retry_text = trans_map.get(item.id)
            if retry_text:
                still_missing = check_protected_terms(item.text, retry_text, protected_terms)
                if not still_missing:
                    # Éxito en reintento
                    cache_key = TranslationCache.compute_key(target_lang, item.text, PROMPT_VERSION)
                    self.cache.set(cache_key, retry_text)
                    results_by_id[item.id] = TranslateItemResult(
                        id=item.id,
                        text=retry_text,
                        status=TranslationItemStatus.OK,
                    )
                    return

        # Si el reintento falló o persistió el problema, devolver original con failed (E6a-P5, P6)
        logger.warning(
            f"Traducción de '{item.id}' falló preservación de términos tras reintento. "
            "Devolviendo original."
        )
        results_by_id[item.id] = TranslateItemResult(
            id=item.id,
            text=item.text,
            status=TranslationItemStatus.FAILED,
        )
