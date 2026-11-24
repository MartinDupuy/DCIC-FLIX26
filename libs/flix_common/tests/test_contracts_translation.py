import pytest
from flix_common.contracts.translation import (
    DEFAULT_LANGUAGE,
    LLM_BATCH_MAX_CHARS,
    LLM_BATCH_MAX_ITEMS,
    MAX_ITEM_TEXT_LENGTH,
    MAX_PROTECTED_TERM_LENGTH,
    MAX_PROTECTED_TERMS,
    MAX_TOTAL_TEXT_LENGTH,
    MAX_TRANSLATE_ITEMS,
    ROUTE_API_TRANSLATE,
    ROUTE_TRANSLATE,
    SupportedLanguage,
    TranslateItem,
    TranslateItemResult,
    TranslateRequest,
    TranslateResponse,
    TranslationErrorCode,
    TranslationErrorResponse,
    TranslationItemStatus,
)
from pydantic import ValidationError


def test_routes_and_constants():
    assert ROUTE_TRANSLATE == "/translate"
    assert ROUTE_API_TRANSLATE == "/api/translate"
    assert MAX_TRANSLATE_ITEMS == 20
    assert MAX_ITEM_TEXT_LENGTH == 4000
    assert MAX_TOTAL_TEXT_LENGTH == 24000
    assert MAX_PROTECTED_TERMS == 30
    assert MAX_PROTECTED_TERM_LENGTH == 100
    assert LLM_BATCH_MAX_ITEMS == 12
    assert LLM_BATCH_MAX_CHARS == 6000
    assert DEFAULT_LANGUAGE == SupportedLanguage.SPANISH


def test_supported_languages():
    expected_langs = {"es", "en", "pt", "fr", "de", "it"}
    actual_langs = {lang.value for lang in SupportedLanguage}
    assert actual_langs == expected_langs


def test_valid_translate_request():
    req = TranslateRequest(
        target_lang=SupportedLanguage.SPANISH,
        items=[
            TranslateItem(id="overview", text="A great movie about dreams within dreams."),
            TranslateItem(id="rev-1", text="Loved the cinematography!"),
        ],
        protected_terms=["Inception", "Leonardo DiCaprio", "Christopher Nolan"],
    )
    assert req.target_lang == "es"
    assert req.source_lang is None
    assert len(req.items) == 2
    assert len(req.protected_terms) == 3


def test_reject_unsupported_language():
    with pytest.raises(ValidationError):
        TranslateRequest(
            target_lang="ru",  # type: ignore
            items=[TranslateItem(id="1", text="Hello")],
        )


def test_reject_duplicate_ids():
    with pytest.raises(ValidationError) as exc:
        TranslateRequest(
            target_lang=SupportedLanguage.SPANISH,
            items=[
                TranslateItem(id="dup_id", text="First text"),
                TranslateItem(id="other_id", text="Second text"),
                TranslateItem(id="dup_id", text="Third text"),
            ],
        )
    assert "IDs duplicados" in str(exc.value)


def test_reject_exceeding_max_items():
    items = [
        TranslateItem(id=f"item_{i}", text=f"Text {i}")
        for i in range(MAX_TRANSLATE_ITEMS + 1)
    ]
    with pytest.raises(ValidationError):
        TranslateRequest(
            target_lang=SupportedLanguage.SPANISH,
            items=items,
        )


def test_reject_exceeding_item_max_length():
    with pytest.raises(ValidationError):
        TranslateItem(id="1", text="x" * (MAX_ITEM_TEXT_LENGTH + 1))


def test_reject_exceeding_total_text_length():
    # 7 ítems de 3.500 caracteres = 24.500 caracteres (> 24.000)
    items = [TranslateItem(id=f"item_{i}", text="a" * 3500) for i in range(7)]
    with pytest.raises(ValidationError) as exc:
        TranslateRequest(
            target_lang=SupportedLanguage.SPANISH,
            items=items,
        )
    assert "Longitud total acumulada de texto" in str(exc.value)


def test_reject_exceeding_max_protected_terms():
    terms = [f"Term {i}" for i in range(MAX_PROTECTED_TERMS + 1)]
    with pytest.raises(ValidationError):
        TranslateRequest(
            target_lang=SupportedLanguage.SPANISH,
            items=[TranslateItem(id="1", text="Some text")],
            protected_terms=terms,
        )


def test_reject_exceeding_protected_term_length():
    with pytest.raises(ValidationError) as exc:
        TranslateRequest(
            target_lang=SupportedLanguage.SPANISH,
            items=[TranslateItem(id="1", text="Some text")],
            protected_terms=["a" * (MAX_PROTECTED_TERM_LENGTH + 1)],
        )
    assert "supera el máximo" in str(exc.value)


def test_valid_translate_response_with_partial_results():
    resp = TranslateResponse(
        items=[
            TranslateItemResult(id="1", text="Texto traducido", status=TranslationItemStatus.OK),
            TranslateItemResult(id="2", text="Original text", status=TranslationItemStatus.FAILED),
        ]
    )
    assert len(resp.items) == 2
    assert resp.items[0].status == "ok"
    assert resp.items[1].status == "failed"


def test_error_response_models():
    err = TranslationErrorResponse(
        error=TranslationErrorCode.PROVIDER_RATE_LIMITED,
        detail="Proveedor temporalmente saturado",
        retry_after=15,
    )
    assert err.error == "provider_rate_limited"
    assert err.retry_after == 15
