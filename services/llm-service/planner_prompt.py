"""Módulo de prompts y parser seguro para el planificador del asistente (E6b-P1, E6b-P11)."""

import json
import re
from typing import Any

from flix_common.contracts.chat import (
    ChatIntent,
    ChatMessage,
    ChatPlannerResult,
)
from flix_common.logger import setup_logger

logger = setup_logger("chat-planner")

SYSTEM_PLANNER_INSTRUCTION = """\
Eres el planificador inteligente de consultas para un catálogo de películas.
Tu única responsabilidad es interpretar la intención del usuario y generar un objeto JSON \
estricto con los parámetros de búsqueda en el catálogo.

El catálogo dispone de películas con géneros estandarizados en inglés:
[Action, Adventure, Animation, Comedy, Crime, Documentary, Drama, Family, Fantasy, \
Film-Noir, History, Horror, Music, Musical, Mystery, Romance, Sci-Fi, Short, Sport, \
Thriller, War, Western].

Reglas para generar el JSON:
1. "intent":
   - "recommend": si el usuario pide recomendaciones o películas de un tipo/tema.
   - "compare": si el usuario pregunta qué tienen en común o compara películas.
   - "other": si es un saludo, despedida, agradecimiento o tema ajeno al cine.
2. "genres": lista de géneros inferidos (mapeados a su nombre en inglés del catálogo).
3. "year_from" y "year_to": números enteros si se menciona una década o período \
(ej. "de los 90" -> year_from: 1990, year_to: 1999).
4. "min_rating": número flotante si se piden las mejores o nota mínima (ej. 7.5 u 8.0).
5. "sort_by": "imdb_rating" (por defecto) o "popularity" (si piden las más votadas).
6. "keywords": conceptos clave o tropos temáticos mencionados (ej. "giro inesperado").
7. "titles": lista de títulos específicos de películas identificados en la conversación.
8. "direct_reply": SOLO si "intent" es "other", escribe una respuesta cortés y concisa en el \
idioma del usuario, presentándote como asistente de cine o respondiendo brevemente antes de \
ofrecer ayuda cinéfila. Si "intent" es "recommend" o "compare", deja este campo en null.

IMPORTANTE: Responde ÚNICAMENTE con el objeto JSON válido, sin texto adicional.
"""


def build_planner_prompt(
    messages: list[ChatMessage],
    user_name: str | None = None,
) -> str:
    """Construye el prompt estructurado con delimitadores XML para el planificador (E6b-P11)."""
    context_lines = []
    if user_name:
        context_lines.append(f'<user_profile name="{user_name}" />')

    context_lines.append("<conversation_history>")
    for msg in messages:
        # Sanitizar etiquetas internas para evitar escape de delimitadores
        safe_content = (
            msg.content.replace("<", "&lt;").replace(">", "&gt;").strip()
        )
        context_lines.append(f'  <turn role="{msg.role}">{safe_content}</turn>')
    context_lines.append("</conversation_history>")

    context_lines.append(
        "\nAnaliza la conversación anterior y genera el plan JSON de búsqueda correspondiente:"
    )
    return "\n".join(context_lines)


def _extract_json_block(text: str) -> str:
    """Limpia fences de markdown o texto envolvente para extraer el JSON."""
    clean = text.strip()
    if clean.startswith("```"):
        # Remover ```json o ``` inicial
        clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
        # Remover ``` final
        clean = re.sub(r"\s*```$", "", clean)
    clean = clean.strip()
    # Buscar el primer '{' y el último '}'
    first_brace = clean.find("{")
    last_brace = clean.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return clean[first_brace : last_brace + 1]
    return clean


def parse_planner_response(
    raw_response: str | None,
    last_user_message: str = "",
) -> ChatPlannerResult:
    """Parsea la respuesta del LLM con fallback resiliente ante JSON inválido (E6b-P1)."""
    if not raw_response or not raw_response.strip():
        logger.warning("Respuesta vacía del planificador. Usando plan de respaldo sin filtros.")
        return ChatPlannerResult(
            intent=ChatIntent.RECOMMEND,
            keywords=[last_user_message[:100]] if last_user_message else [],
        )

    json_str = _extract_json_block(raw_response)
    try:
        data: dict[str, Any] = json.loads(json_str)
        if not isinstance(data, dict):
            raise ValueError("El JSON no es un diccionario")

        # Intent seguro
        intent_raw = str(data.get("intent", "recommend")).lower().strip()
        if intent_raw == "compare":
            intent = ChatIntent.COMPARE
        elif intent_raw == "other":
            intent = ChatIntent.OTHER
        else:
            intent = ChatIntent.RECOMMEND

        # Genres seguro
        raw_genres = data.get("genres", [])
        genres = (
            [str(g).strip() for g in raw_genres if g]
            if isinstance(raw_genres, list)
            else []
        )

        # Rango de años seguro
        year_from = data.get("year_from")
        year_to = data.get("year_to")
        y_from = (
            int(year_from)
            if isinstance(year_from, (int, str)) and str(year_from).isdigit()
            else None
        )
        y_to = (
            int(year_to)
            if isinstance(year_to, (int, str)) and str(year_to).isdigit()
            else None
        )

        # Min rating
        min_r = data.get("min_rating")
        rating_val = None
        if min_r is not None:
            try:
                r_float = float(min_r)
                if 0.0 <= r_float <= 10.0:
                    rating_val = r_float
            except (ValueError, TypeError):
                rating_val = None

        sort_by = str(data.get("sort_by", "imdb_rating")).strip()
        if sort_by not in ("imdb_rating", "popularity"):
            sort_by = "imdb_rating"

        keywords = (
            [str(k).strip() for k in data.get("keywords", []) if k]
            if isinstance(data.get("keywords"), list)
            else []
        )
        titles = (
            [str(t).strip() for t in data.get("titles", []) if t]
            if isinstance(data.get("titles"), list)
            else []
        )
        direct_reply = (
            str(data["direct_reply"]).strip() if data.get("direct_reply") else None
        )

        return ChatPlannerResult(
            intent=intent,
            genres=genres,
            year_from=y_from,
            year_to=y_to,
            min_rating=rating_val,
            sort_by=sort_by,
            keywords=keywords,
            titles=titles,
            direct_reply=direct_reply,
        )

    except Exception as e:
        logger.warning(
            f"Fallo al parsear JSON del planificador ({e}): '{raw_response[:100]}'. "
            "Aplicando respaldo como consulta abierta sin filtros."
        )
        return ChatPlannerResult(
            intent=ChatIntent.RECOMMEND,
            keywords=[last_user_message[:100]] if last_user_message else [],
        )
