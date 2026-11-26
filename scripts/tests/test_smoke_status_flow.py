from smoke_status_flow import validate_status_sequence


def test_validate_status_sequence_valid_flow() -> None:
    samples = [
        {"phase": "cleaning", "progress": 0, "recommender_ready": False},
        {"phase": "cleaning", "progress": 50, "recommender_ready": False},
        {"phase": "indexing", "progress": 100, "recommender_ready": False},
        {"phase": "ready", "progress": 100, "recommender_ready": True},
    ]
    assert validate_status_sequence(samples) == []


def test_validate_status_sequence_i1_ready_without_recommender() -> None:
    samples = [
        {"phase": "cleaning", "progress": 100, "recommender_ready": False},
        {"phase": "ready", "progress": 100, "recommender_ready": False},
    ]
    violations = validate_status_sequence(samples)
    assert len(violations) == 1
    assert "(I1)" in violations[0]


def test_validate_status_sequence_i2_phase_regression() -> None:
    samples = [
        {"phase": "indexing", "progress": 100, "recommender_ready": False},
        {"phase": "cleaning", "progress": 100, "recommender_ready": False},
    ]
    violations = validate_status_sequence(samples)
    assert len(violations) == 1
    assert "(I2)" in violations[0]


def test_validate_status_sequence_i3_progress_regression() -> None:
    samples = [
        {"phase": "cleaning", "progress": 60, "recommender_ready": False},
        {"phase": "cleaning", "progress": 40, "recommender_ready": False},
    ]
    violations = validate_status_sequence(samples)
    assert len(violations) == 1
    assert "(I3)" in violations[0]
