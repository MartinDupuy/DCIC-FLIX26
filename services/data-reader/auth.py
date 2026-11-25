import hmac
import os
from collections.abc import Callable

from fastapi import Depends, Header, HTTPException, status
from flix_common.logger import setup_logger

logger = setup_logger("data-reader-auth")

# Servicios internos autorizados para interactuar con data-reader
ALLOWED_CALLERS = {
    "cleaning_agent",
    "catalog",
    "recommender",
    "user_service",
}

# Matriz centralizada de permisos RBAC granular (único mapa canónico en código)
ENDPOINT_SCOPES: dict[str, tuple[str, ...]] = {
    # Películas y Catálogo
    "GET:/movies": ("catalog", "recommender", "cleaning_agent"),
    "POST:/movies/batch": ("catalog", "recommender", "cleaning_agent", "user_service"),
    "GET:/movies/{movie_id}": ("catalog", "recommender", "cleaning_agent", "user_service"),
    "GET:/movies/count": ("catalog", "recommender", "cleaning_agent"),
    "GET:/genres": ("catalog", "cleaning_agent"),
    # Reseñas
    "GET:/reviews": ("catalog", "recommender", "cleaning_agent"),
    "POST:/reviews/batch": ("cleaning_agent",),
    "GET:/reviews/count": ("catalog", "recommender", "cleaning_agent"),
    "GET:/movies/{movie_id}/reviews": ("catalog", "recommender", "cleaning_agent", "user_service"),
    # Usuarios (estrictamente restringido a user_service por mínimo privilegio)
    "GET:/users": ("user_service",),
    "GET:/users/{user_id}": ("user_service",),
    "GET:/users/{user_id}/reviews": ("user_service",),
    # Estado de curación (lookup de lectura singleton)
    "GET:/curation-state": ("catalog", "recommender", "user_service", "cleaning_agent"),
    # Auditoría
    "GET:/audit/summary": ("catalog", "cleaning_agent"),
    "GET:/audit/details": ("catalog", "cleaning_agent", "recommender"),
}

# Tuplas de scope derivadas del mapa canónico ENDPOINT_SCOPES para dependencias FastAPI
SCOPE_MOVIES_READ = ENDPOINT_SCOPES["GET:/movies"]
SCOPE_MOVIES_BATCH = ENDPOINT_SCOPES["POST:/movies/batch"]
SCOPE_MOVIE_DETAIL = ENDPOINT_SCOPES["GET:/movies/{movie_id}"]
SCOPE_GENRES = ENDPOINT_SCOPES["GET:/genres"]
SCOPE_REVIEWS_READ = ENDPOINT_SCOPES["GET:/reviews"]
SCOPE_REVIEWS_BATCH = ENDPOINT_SCOPES["POST:/reviews/batch"]
SCOPE_USERS = ENDPOINT_SCOPES["GET:/users"]
SCOPE_CURATION_STATE = ENDPOINT_SCOPES["GET:/curation-state"]
SCOPE_AUDIT = ENDPOINT_SCOPES["GET:/audit/summary"]
SCOPE_AUDIT_DETAILS = ENDPOINT_SCOPES["GET:/audit/details"]

# Cache de tokens cargados en el arranque
_cached_tokens: dict[str, str] = {}


def load_service_tokens(secrets_dir: str = "/run/secrets") -> dict[str, str]:
    """Carga una sola vez los tokens de servicio autorizados desde /run/secrets/."""
    global _cached_tokens
    if _cached_tokens:
        return _cached_tokens

    tokens: dict[str, str] = {}
    caller_token_files = {
        "cleaning_agent": "cleaning_agent_token",
        "catalog": "catalog_token",
        "recommender": "recommender_token",
        "user_service": "user_service_token",
    }

    for caller, filename in caller_token_files.items():
        path = os.path.join(secrets_dir, filename)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    token_val = f.read().strip()
                    if token_val:
                        tokens[caller] = token_val
            except OSError as e:
                logger.error(f"Error al leer token para {caller} en {path}: {e}")

    _cached_tokens = tokens
    return _cached_tokens


def clear_tokens_cache() -> None:
    """Helper para tests: resetea la caché de tokens."""
    global _cached_tokens
    _cached_tokens = {}


def get_current_caller(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    """Valida la cabecera Authorization: Bearer <token> y devuelve el nombre del caller."""
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cabecera Authorization ausente",
            headers={"WWW-Authenticate": "Bearer"},
        )

    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Formato de autorización inválido. Debe ser 'Bearer <token>'",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = parts[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token Bearer vacío",
            headers={"WWW-Authenticate": "Bearer"},
        )

    tokens = load_service_tokens()
    for caller, valid_token in tokens.items():
        if valid_token and hmac.compare_digest(token, valid_token):
            return caller

    # Si el token no coincide con ningún servicio autorizado
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Token no autorizado o servicio no reconocido",
    )


def require_caller(*allowed_callers: str) -> Callable[[str], str]:
    """Fabrica una dependencia de FastAPI que valida que el caller esté en la lista permitida."""

    def dependency(caller: str = Depends(get_current_caller)) -> str:
        if caller not in allowed_callers:
            logger.warning(
                f"Acceso denegado: el servicio '{caller}' no tiene permisos para este endpoint"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"El servicio '{caller}' no tiene permisos para acceder a este recurso",
            )
        return caller

    return dependency
