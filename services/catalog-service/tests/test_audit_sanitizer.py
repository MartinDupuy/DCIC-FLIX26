from audit_sanitizer import sanitize_audit_dict, sanitize_audit_entry


def test_sanitize_audit_dict_removes_emails() -> None:
    data = {
        "review_id": "r1",
        "user_email": "alice@example.com",
        "email": "backup@test.com",
        "nested": {
            "USER_EMAIL": "nested@example.com",
            "rating": 5,
        },
        "list_items": [
            {"user_id": "u1", "Email": "in_list@example.com"},
            {"rating": 4},
        ],
    }
    cleaned = sanitize_audit_dict(data)
    assert "user_email" not in cleaned
    assert "email" not in cleaned
    assert "USER_EMAIL" not in cleaned["nested"]
    assert cleaned["nested"]["rating"] == 5
    assert "Email" not in cleaned["list_items"][0]
    assert cleaned["list_items"][0]["user_id"] == "u1"
    assert cleaned["list_items"][1]["rating"] == 4


def test_sanitize_audit_entry() -> None:
    entry = {
        "entry_id": "e1",
        "anomaly_type": "duplicate_review",
        "entity_type": "review",
        "entity_id": "r123",
        "description": "Colisión de voto",
        "before": {
            "review_id": "r123",
            "user_email": "victim@example.com",
            "rating": 2,
        },
        "after": {
            "canonical_id": "r120",
            "email": "canonical@example.com",
        },
    }
    cleaned = sanitize_audit_entry(entry)
    assert cleaned["entry_id"] == "e1"
    assert "user_email" not in cleaned["before"]
    assert cleaned["before"]["rating"] == 2
    assert "email" not in cleaned["after"]
    assert cleaned["after"]["canonical_id"] == "r120"
