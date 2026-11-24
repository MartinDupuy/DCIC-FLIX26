"""Módulo de autenticación interna para llm-service (C-P2)."""

import hmac
import os

from fastapi import Header, HTTPException, status
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret_optional

logger = setup_logger("llm-auth")
TOKEN_SECRET_NAME = "llm_service_token"

_cached_token: str | None = None


def load_service_token() -> str:
    """Carga y cachea el token interno de llm-service."""
    global _cached_token
    if _cached_token:
        return _cached_token

    token = load_secret_optional(TOKEN_SECRET_NAME) or os.getenv("LLM_SERVICE_TOKEN", "")
    token_clean = token.strip()
    if token_clean:
        _cached_token = token_clean
    return token_clean


def clear_token_cache() -> None:
    """Helper para tests."""
    global _cached_token
    _cached_token = None


def require_llm_token(authorization: str | None = Header(default=None)) -> str:
    """Valida el token Bearer recibido en la cabecera Authorization."""
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cabecera Authorization requerida",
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
    expected_token = load_service_token()

    # Si expected_token está vacío, rechazar por seguridad
    if not expected_token:
        logger.error("Token de servicio no configurado en llm-service")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Servicio no configurado para aceptar peticiones externas",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not hmac.compare_digest(token, expected_token):
        logger.warning("Token inválido recibido en llamada interna a llm-service")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token no autorizado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return "api-gateway"
