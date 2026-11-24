"""Caché LRU en memoria para llm-service (E6a-P3)."""

import hashlib
import threading
from collections import OrderedDict

DEFAULT_CACHE_CAPACITY = 2000


class TranslationCache:
    """Caché LRU thread-safe en memoria para traducciones frecuentes."""

    def __init__(self, capacity: int = DEFAULT_CACHE_CAPACITY):
        self.capacity = capacity
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def compute_key(target_lang: str, text: str, prompt_version: str = "v1") -> str:
        """Calcula una clave unívoca basada en idioma destino, hash del texto y versión."""
        text_hash = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()
        return f"{target_lang}:{text_hash}:{prompt_version}"

    def get(self, key: str) -> str | None:
        """Recupera un valor de la caché marcándolo como recién usado."""
        with self._lock:
            if key not in self._cache:
                return None
            self._cache.move_to_end(key)
            return self._cache[key]

    def set(self, key: str, value: str) -> None:
        """Almacena un valor en la caché desalojando el menos recientemente usado si excede."""
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = value
            if len(self._cache) > self.capacity:
                self._cache.popitem(last=False)

    def clear(self) -> None:
        """Limpia todas las entradas de la caché."""
        with self._lock:
            self._cache.clear()

    def size(self) -> int:
        with self._lock:
            return len(self._cache)
