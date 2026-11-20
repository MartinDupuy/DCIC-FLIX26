import hmac
import os

from fastapi import Depends, Header, HTTPException, status
from flix_common.logger import setup_logger

logger = setup_logger("data-writer-auth")

# Cache del token de cleaning-agent cargado en arranque
_cached_cleaning_agent_token: str | None = None


def load_cleaning_agent_token(secrets_dir: str = "/run/secrets") -> str:
    """Carga una sola vez el token exclusivo de cleaning-agent desde secrets_dir."""
    global _cached_cleaning_agent_token
    if _cached_cleaning_agent_token:
        return _cached_cleaning_agent_token

    path = os.path.join(secrets_dir, "cleaning_agent_token")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                val = f.read().strip()
                if val:
                    _cached_cleaning_agent_token = val
                    return _cached_cleaning_agent_token
                logger.error(f"El archivo de secreto en {path} está vacío")
        except OSError as e:
            logger.error(f"Error al leer {path}: {e}")

    logger.warning("No se pudo cargar cleaning_agent_token; escrituras bloqueadas")
    _cached_cleaning_agent_token = ""
    return _cached_cleaning_agent_token


def clear_token_cache() -> None:
    """Helper para testing."""
    global _cached_cleaning_agent_token
    _cached_cleaning_agent_token = None


def get_current_caller(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    """Valida que la petición provenga exclusivamente de cleaning-agent."""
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

    expected_token = load_cleaning_agent_token()
    # Si expected_token está vacío (error de arranque), nunca permitir coincidencia con token vacío
    if not expected_token:
        logger.warning("Rechazo de acceso: token de servicio no configurado en data-writer")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso no autorizado a la capa de escritura",
        )

    if hmac.compare_digest(token, expected_token):
        return "cleaning_agent"

    logger.warning("Acceso denegado a data-writer: token no autorizado o llamador ajeno")
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Acceso exclusivo para cleaning-agent",
    )


def require_cleaning_agent(caller: str = Depends(get_current_caller)) -> str:
    """Dependencia de FastAPI que asegura que el llamador sea cleaning-agent."""
    return caller
