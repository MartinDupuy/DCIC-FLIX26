import pytest

from flix_common.secrets import load_secret, load_secret_optional


def test_load_secret_from_file(tmp_path):
    secret_file = tmp_path / "test_password"
    secret_file.write_text("s3cr3t_p@ss\n", encoding="utf-8")

    val = load_secret("test_password", secrets_dir=tmp_path)
    assert val == "s3cr3t_p@ss"


def test_load_secret_from_env_exact(monkeypatch, tmp_path):
    monkeypatch.setenv("my_key", "env_value_123")
    val = load_secret("my_key", secrets_dir=tmp_path)
    assert val == "env_value_123"


def test_load_secret_from_env_uppercase(monkeypatch, tmp_path):
    monkeypatch.setenv("MY_KEY_UPPER", "env_value_456")
    val = load_secret("my_key_upper", secrets_dir=tmp_path)
    assert val == "env_value_456"


def test_load_secret_default_when_missing(tmp_path):
    val = load_secret("non_existent", default="fallback", secrets_dir=tmp_path)
    assert val == "fallback"


def test_load_secret_raises_when_missing_and_no_default(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_secret("non_existent", secrets_dir=tmp_path)


def test_load_secret_optional_returns_none_when_missing(tmp_path):
    val = load_secret_optional("non_existent", secrets_dir=tmp_path)
    assert val is None
