"""Pruebas unitarias para scripts/smoke_cleaning_pipeline.py (validación de consistencia)."""

from scripts.smoke_cleaning_pipeline import (
    extract_imputation_counts,
    validate_audit_consistency,
    validate_llm_provenance,
)


def test_validate_audit_consistency_success():
    """Valida que un resumen de auditoría coherente con la línea base pase sin errores."""
    summary = {
        "total_anomalies": 64893,
        "by_type": {
            "invalid_title": 417,
            "invalid_year": 411,
            "invalid_runtime": 333,
            "unformatted_genres": 662,
            "duplicate_movie": 689,
            "invalid_rating": 1276,
            "trash_review": 1491,
            "invalid_date": 59997,
            "orphan_review": 100,
            "duplicate_review": 117,
        },
        "by_entity": {
            "movie": 2512,
            "review": 62381,
        },
        "unresolvable_reviews_count": 0,
    }

    errors = validate_audit_consistency(
        audit_summary=summary,
        movie_count=19153,
        review_count=58000,
    )
    assert errors == []


def test_validate_audit_consistency_detects_false_positives():
    """Valida que la función detecte si renacen falsos positivos (ej. duplicados sin cluster)."""
    # 712 duplicados (como antes de FIX-L4) o películas sobrevivientes erróneas
    corrupted_summary = {
        "total_anomalies": 64916,
        "by_type": {
            "invalid_title": 417,
            "invalid_year": 411,
            "invalid_runtime": 333,
            "unformatted_genres": 662,
            "duplicate_movie": 712,  # Error: no aplicó clustering de plots
            "trash_review": 954,  # Error: no aplicó FIX-L5
            "invalid_date": 59616,  # Error: no aplicó FIX-L6
        },
        "by_entity": {
            "movie": 2535,
            "review": 62381,
        },
    }

    errors = validate_audit_consistency(
        audit_summary=corrupted_summary,
        movie_count=19130,  # 19842 - 712
    )
    assert len(errors) >= 3
    assert any("duplicate_movie esperado exactamente 689" in e for e in errors)
    assert any("trash_review esperado >= 1491" in e for e in errors)
    assert any("Total películas sobrevivientes esperado 19153" in e for e in errors)


def test_validate_llm_provenance_all_llm():
    summary = {
        "breakdown": [
            {"anomaly_type": "imputed_rating", "imputation_method": "llm", "count": 900},
            {"anomaly_type": "unresolvable_rating", "imputation_method": "llm", "count": 50},
        ]
    }
    assert extract_imputation_counts(summary) == {"llm": 900, "fallback": 0, "unresolvable": 50}
    assert validate_llm_provenance(summary, require_llm=True) == []


def test_validate_llm_provenance_mixed_llm_and_fallback():
    summary = {
        "breakdown": [
            {"anomaly_type": "imputed_rating", "imputation_method": "llm", "count": 500},
            {"anomaly_type": "imputed_rating", "imputation_method": "fallback", "count": 430},
        ]
    }
    assert validate_llm_provenance(summary, require_llm=True) == []


def test_validate_llm_provenance_only_fallback_and_unresolvable():
    summary = {
        "breakdown": [
            {"anomaly_type": "imputed_rating", "imputation_method": "fallback", "count": 930},
            {"anomaly_type": "unresolvable_rating", "imputation_method": "llm", "count": 1200},
        ]
    }
    assert validate_llm_provenance(summary, require_llm=False) == []
    violations = validate_llm_provenance(summary, require_llm=True)
    assert len(violations) == 1
    assert "llm=0" in violations[0]

