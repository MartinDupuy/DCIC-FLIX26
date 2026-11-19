import base64
import json
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException, status


def encode_cursor(doc: dict[str, Any]) -> str:
    """Codifica de forma opaca el _id del documento en base64: {'t': 'oid'|'str', 'v': '...'}."""
    raw_id = doc.get("_id")
    if isinstance(raw_id, ObjectId):
        payload = {"t": "oid", "v": str(raw_id)}
    else:
        payload = {"t": "str", "v": str(raw_id)}

    json_str = json.dumps(payload, separators=(",", ":"))
    return base64.urlsafe_b64encode(json_str.encode("utf-8")).decode("utf-8")


def decode_cursor(cursor_str: str) -> Any:
    """Decodifica un cursor opaco a un valor comparable con MongoDB (_id).

    Lanza HTTPException 400 si el cursor está malformado.
    """
    try:
        json_bytes = base64.urlsafe_b64decode(cursor_str.encode("utf-8"))
        data = json.loads(json_bytes.decode("utf-8"))
        t = data.get("t")
        v = data.get("v")
        if not t or v is None:
            raise ValueError("Payload de cursor incompleto")

        if t == "oid":
            return ObjectId(v)
        elif t == "str":
            return str(v)
        else:
            raise ValueError(f"Tipo de cursor desconocido: {t}")
    except (ValueError, TypeError, json.JSONDecodeError, InvalidId) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cursor de paginación inválido o malformado: {e}",
        ) from e


def normalize_id(doc: dict[str, Any]) -> dict[str, Any]:
    """Reemplaza '_id' de MongoDB por 'id' como cadena estándar en el diccionario."""
    if "_id" in doc:
        raw_id = doc.pop("_id")
        doc["id"] = str(raw_id)
    return doc


def build_id_query(entity_id: str) -> dict[str, Any]:
    """Construye un query tolerante por ID admitiendo tanto ObjectId como string literal."""
    candidates: list[Any] = [entity_id]
    if ObjectId.is_valid(entity_id):
        try:
            candidates.append(ObjectId(entity_id))
        except (InvalidId, TypeError):
            pass
    return {"_id": {"$in": candidates}}


def build_movie_id_query(movie_id: str) -> dict[str, Any]:
    """Construye un query tolerante para movie_id en reseñas admitiendo ObjectId o string."""
    candidates: list[Any] = [movie_id]
    if ObjectId.is_valid(movie_id):
        try:
            candidates.append(ObjectId(movie_id))
        except (InvalidId, TypeError):
            pass
    return {"movie_id": {"$in": candidates}}
