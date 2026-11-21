from typing import Any

SENSITIVE_KEYS = {"user_email", "email", "useremail"}


def sanitize_audit_dict(data: Any) -> Any:
    """Elimina recursivamente cualquier clave sensible (user_email/email) de un diccionario o lista."""
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for k, v in data.items():
            if str(k).lower() in SENSITIVE_KEYS:
                continue
            cleaned[k] = sanitize_audit_dict(v)
        return cleaned
    if isinstance(data, list):
        return [sanitize_audit_dict(item) for item in data]
    return data


def sanitize_audit_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Sanea una entrada de auditoría asegurando que before y after no contengan datos personales."""
    cleaned = dict(entry)
    if "before" in cleaned and cleaned["before"] is not None:
        cleaned["before"] = sanitize_audit_dict(cleaned["before"])
    if "after" in cleaned and cleaned["after"] is not None:
        cleaned["after"] = sanitize_audit_dict(cleaned["after"])
    return cleaned
