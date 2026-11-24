import pytest
from flix_common.contracts.chat import (
    CHAT_RATE_LIMIT_PER_MINUTE,
    MAX_CANDIDATE_OVERVIEW_LENGTH,
    MAX_CANDIDATES_CONTEXT,
    MAX_CANDIDATES_RETRIEVED,
    MAX_CHAT_MESSAGES,
    MAX_MESSAGE_CONTENT_LENGTH,
    MAX_OUTPUT_TOKENS,
    ROUTE_API_CHAT,
    ROUTE_CHAT,
    ChatErrorCode,
    ChatErrorResponse,
    ChatIntent,
    ChatMessage,
    ChatPick,
    ChatPlannerResult,
    ChatRequest,
    ChatResponse,
    ChatRole,
)
from pydantic import ValidationError


def test_chat_constants():
    assert ROUTE_CHAT == "/chat"
    assert ROUTE_API_CHAT == "/api/chat"
    assert MAX_CHAT_MESSAGES == 12
    assert MAX_MESSAGE_CONTENT_LENGTH == 800
    assert MAX_CANDIDATES_RETRIEVED == 30
    assert MAX_CANDIDATES_CONTEXT == 15
    assert MAX_OUTPUT_TOKENS == 600
    assert CHAT_RATE_LIMIT_PER_MINUTE == 10
    assert MAX_CANDIDATE_OVERVIEW_LENGTH == 300


def test_chat_message_valid():
    msg1 = ChatMessage(role=ChatRole.USER, content="Hola")
    assert msg1.role == ChatRole.USER
    assert msg1.content == "Hola"

    msg2 = ChatMessage(role=ChatRole.ASSISTANT, content="¡Hola! ¿En qué te ayudo?")
    assert msg2.role == ChatRole.ASSISTANT


def test_chat_message_validation_limits():
    # Contenido vacío rechazado
    with pytest.raises(ValidationError):
        ChatMessage(role=ChatRole.USER, content="")

    # Contenido superior a 800 caracteres rechazado
    with pytest.raises(ValidationError):
        ChatMessage(role=ChatRole.USER, content="A" * 801)

    # Contenido de exactamente 800 caracteres aceptado
    valid_max = ChatMessage(role=ChatRole.USER, content="A" * 800)
    assert len(valid_max.content) == 800

    # Rol inválido rechazado
    with pytest.raises(ValidationError):
        ChatMessage(role="invalid_role", content="Texto")

    # Campos extras prohibidos
    with pytest.raises(ValidationError):
        ChatMessage(role=ChatRole.USER, content="Texto", extra_field="hack")


def test_chat_request_valid():
    req = ChatRequest(
        messages=[
            ChatMessage(role=ChatRole.USER, content="Recomendame ciencia ficción de los 90"),
        ],
        user_name="Martín",
        preferred_language="es",
    )
    assert len(req.messages) == 1
    assert req.user_name == "Martín"
    assert req.preferred_language == "es"


def test_chat_request_messages_count_limits():
    # Mensajes vacíos rechazados
    with pytest.raises(ValidationError):
        ChatRequest(messages=[])

    # 12 mensajes aceptados (límite superior E6b-P3)
    msgs_12 = [ChatMessage(role=ChatRole.USER, content=f"Msg {i}") for i in range(12)]
    req_12 = ChatRequest(messages=msgs_12)
    assert len(req_12.messages) == 12

    # 13 mensajes rechazados
    msgs_13 = [ChatMessage(role=ChatRole.USER, content=f"Msg {i}") for i in range(13)]
    with pytest.raises(ValidationError):
        ChatRequest(messages=msgs_13)


def test_chat_pick_model():
    pick = ChatPick(
        movie_id="573a139bf29313caabcf3d23",
        title="The Matrix",
        year=1999,
        justification="Una obra maestra de la ciencia ficción de los 90 con un giro inolvidable.",
        poster="http://example.com/matrix.jpg",
    )
    assert pick.movie_id == "573a139bf29313caabcf3d23"
    assert pick.title == "The Matrix"
    assert pick.year == 1999
    assert "obra maestra" in pick.justification
    assert pick.poster == "http://example.com/matrix.jpg"


def test_chat_response_model():
    resp = ChatResponse(
        reply="Te recomiendo estas grandes películas de los 90:",
        picks=[
            ChatPick(
                movie_id="m1",
                title="The Matrix",
                year=1999,
                justification="Giro revolucionario en la realidad simulada.",
            )
        ],
    )
    assert len(resp.picks) == 1
    assert resp.picks[0].title == "The Matrix"
    assert resp.reply.startswith("Te recomiendo")

    # Respuesta vacía de picks válida (ej: si intent == other o sin recomendaciones)
    resp_empty_picks = ChatResponse(reply="No encontré películas exactas.")
    assert resp_empty_picks.picks == []


def test_chat_error_response_model():
    err = ChatErrorResponse(
        error=ChatErrorCode.PROVIDER_RATE_LIMITED,
        detail="Límite de tasa temporal alcanzado",
        retryable=True,
    )
    assert err.error == "provider_rate_limited"
    assert err.retryable is True


def test_chat_planner_result_model():
    plan = ChatPlannerResult(
        intent=ChatIntent.RECOMMEND,
        genres=["Sci-Fi"],
        year_from=1990,
        year_to=1999,
        min_rating=8.0,
        keywords=["giro inesperado", "simulación"],
        titles=[],
    )
    assert plan.intent == ChatIntent.RECOMMEND
    assert plan.genres == ["Sci-Fi"]
    assert plan.year_from == 1990
    assert plan.year_to == 1999
    assert plan.min_rating == 8.0
    assert plan.sort_by == "imdb_rating"

    # Comparación
    compare_plan = ChatPlannerResult(
        intent=ChatIntent.COMPARE,
        titles=["Inception", "Interstellar"],
    )
    assert compare_plan.intent == ChatIntent.COMPARE
    assert compare_plan.titles == ["Inception", "Interstellar"]

    # Otro tema (direct_reply)
    other_plan = ChatPlannerResult(
        intent=ChatIntent.OTHER,
        direct_reply="Soy un asistente especializado en cine. ¿Querés que hablemos de películas?",
    )
    assert other_plan.intent == ChatIntent.OTHER
    assert "asistente especializado en cine" in (other_plan.direct_reply or "")
