import os
from pathlib import Path

DEFAULT_SECRETS_DIR = "/run/secrets"


def get_secrets_dir(custom_dir: str | Path | None = None) -> Path:
    if custom_dir is not None:
        return Path(custom_dir)
    return Path(os.getenv("SECRETS_DIR", DEFAULT_SECRETS_DIR))


def load_secret(
    name: str,
    default: str | None = None,
    secrets_dir: str | Path | None = None,
) -> str:
    """Lee un secreto desde el archivo montado en secrets_dir.

    Si no existe el archivo, busca la variable de entorno correspondiente
    (nombre exacto o en mayúsculas). Si ninguna existe y se proveyó default,
    retorna default. De lo contrario, lanza FileNotFoundError.
    """
    secret_path = get_secrets_dir(secrets_dir) / name

    if secret_path.is_file():
        return secret_path.read_text(encoding="utf-8").strip()

    # Fallback a variable de entorno
    env_val = os.getenv(name) or os.getenv(name.upper())
    if env_val is not None:
        return env_val.strip()

    if default is not None:
        return default

    raise FileNotFoundError(
        f"Secreto '{name}' no encontrado en {secret_path} ni en variables de entorno."
    )


def load_secret_optional(
    name: str,
    default: str | None = None,
    secrets_dir: str | Path | None = None,
) -> str | None:
    """Versión opcional de load_secret que retorna None si no existe."""
    try:
        return load_secret(name, default=default, secrets_dir=secrets_dir)
    except FileNotFoundError:
        return None
