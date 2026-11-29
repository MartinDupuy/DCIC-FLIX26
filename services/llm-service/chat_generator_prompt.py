"""Prompts y parser seguro para el generador del asistente cinéfilo (E6b-P2, P5, P10, P11)."""

import json
import re
from typing import Any

from flix_common.contracts.chat import (
    ChatMessage,
    ChatPick,
    ChatResponse,
)
from flix_common.contracts.data_reader import CatalogCandidate
from flix_common.logger import setup_logger

logger = setup_logger("chat-generator")

SYSTEM_GENERATOR_INSTRUCTION = """\
Eres el Asistente Cinéfilo de DCIC-Flix26, un experto en cine conversacional y apasionado.
Tu propósito es responder consultas y recomendar basándote EXCLUSIVAMENTE en las películas \
disponibles en el catálogo provisto en <catalog_candidates>.

REGLAS ESTRICTAS DE RESPUESTA:
1. Recomienda ÚNICAMENTE películas que aparezcan en <catalog_candidates> \
(máximo 3 películas en "picks").
2. En "picks", cada elemento debe tener:
   - "movie_id": el ID exacto en <catalog_candidates>.
   - "title": el título original exacto del catálogo.
   - "year": el año numérico del catálogo.
   - "justification": 1 oración concisa (máximo 120 caracteres) basada en el catálogo.
3. Si el usuario preguntó o comparó películas específicas y NO aparecen en <catalog_candidates>, \
indica amablemente en "reply" que no están disponibles en el catálogo y devuelve "picks": [] \
(nunca inventes comparaciones con películas que no pidió).
4. Conserva siempre los títulos originales sin traducirlos y responde en el idioma del usuario.
5. Limítate al ámbito cinematográfico.
6. Formato de salida: responde ÚNICAMENTE con un objeto JSON válido:
{
  "reply": "respuesta conversacional concisa",
  "picks": [
    {
      "movie_id": "id_del_candidato",
      "title": "Titulo Original",
      "year": 1999,
      "justification": "Justificación breve"
    }
  ]
}
"""


def build_generator_prompt(
    messages: list[ChatMessage],
    candidates: list[CatalogCandidate],
    user_name: str | None = None,
    preferred_language: str = "es",
) -> str:
    """Construye el prompt estructurado para el generador final (E6b-P5, E6b-P11)."""
    lines = []
    if user_name:
        lines.append(
            f'<user_profile name="{user_name}" preferred_language="{preferred_language}" />'
        )

    lines.append("<catalog_candidates>")
    for c in candidates:
        genres_str = ", ".join(c.genres) if c.genres else "N/A"
        rating_str = f"{c.imdb_rating:.1f}" if c.imdb_rating is not None else "N/A"
        overview_safe = (c.overview or "").replace("<", "&lt;").replace(">", "&gt;").strip()
        lines.append(f'  <movie id="{c.id}">')
        lines.append(f"    <title>{c.title}</title>")
        lines.append(f"    <year>{c.year if c.year else 'N/A'}</year>")
        lines.append(f"    <genres>{genres_str}</genres>")
        lines.append(f"    <imdb_rating>{rating_str}</imdb_rating>")
        lines.append(f"    <overview>{overview_safe[:150]}</overview>")
        lines.append("  </movie>")
    lines.append("</catalog_candidates>\n")

    lines.append("<conversation_history>")
    for msg in messages:
        safe_content = msg.content.replace("<", "&lt;").replace(">", "&gt;").strip()
        lines.append(f'  <turn role="{msg.role}">{safe_content}</turn>')
    lines.append("</conversation_history>\n")

    lines.append(
        "Genera tu respuesta conversacional en JSON con 'reply' y 'picks' "
        "usando únicamente los candidatos provistos:"
    )
    return "\n".join(lines)


def _extract_json(text: str) -> str:
    clean = text.strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\s*```$", "", clean)
    clean = clean.strip()
    first_b = clean.find("{")
    last_b = clean.rfind("}")
    if first_b != -1 and last_b != -1 and last_b > first_b:
        return clean[first_b : last_b + 1]
    return clean


def parse_generator_response(
    raw_response: str | None,
    valid_candidates: list[CatalogCandidate],
) -> ChatResponse:
    """Parsea la respuesta del modelo y valida determinísticamente los picks (E6b-P5)."""
    valid_map = {c.id: c for c in valid_candidates}
    valid_by_title = {
        c.title.strip().lower(): c for c in valid_candidates if c.title and c.title.strip()
    }

    if not raw_response or not raw_response.strip():
        logger.warning("Respuesta vacía del generador LLM.")
        return ChatResponse(
            reply="Disculpas, no pude generar una recomendación en este momento.",
            picks=[],
        )

    json_str = _extract_json(raw_response)
    try:
        data: dict[str, Any] = json.loads(json_str)
        reply = str(data.get("reply", "")).strip()
        if not reply:
            reply = "Aquí tienes algunas opciones interesantes de nuestro catálogo:"

        raw_picks = data.get("picks", [])
        validated_picks: list[ChatPick] = []

        if isinstance(raw_picks, list):
            for p in raw_picks:
                if not isinstance(p, dict):
                    continue
                mid = str(p.get("movie_id", "")).strip()
                raw_title = str(p.get("title", "")).strip().lower()

                # Control estricto anti-alucinaciones (E6b-P5):
                # Aceptar por movie_id exacto o título exacto dentro de valid_candidates
                candidate = valid_map.get(mid) or valid_by_title.get(raw_title)
                if candidate is not None:
                    justification = str(p.get("justification", "")).strip()
                    if not justification:
                        justification = f"Excelente recomendación de {candidate.title}."

                    validated_picks.append(
                        ChatPick(
                            movie_id=candidate.id,
                            title=candidate.title,
                            year=candidate.year,
                            justification=justification,
                            poster=candidate.poster,
                        )
                    )
                else:
                    logger.warning(
                        f"Descarte silencioso de película alucinada o ausente: '{mid}'"
                    )

        return ChatResponse(reply=reply, picks=validated_picks[:3])

    except Exception as e:
        logger.warning(f"Fallo al parsear JSON del generador ({e}): '{raw_response[:80]}'")
        prose_reply = raw_response.strip()
        if prose_reply.lstrip().startswith("{") or '"reply"' in prose_reply:
            match = re.search(r'"reply"\s*:\s*"((?:[^"\\]|\\.)*)"', prose_reply)
            if match:
                try:
                    extracted = json.loads(f'"{match.group(1)}"')
                    if isinstance(extracted, str) and extracted.strip():
                        return ChatResponse(reply=extracted.strip(), picks=[])
                except Exception:
                    pass
            return ChatResponse(
                reply="Te sugiero explorar las opciones destacadas del catálogo.",
                picks=[],
            )
        return ChatResponse(reply=prose_reply, picks=[])
