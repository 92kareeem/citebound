"""What get_settings() guarantees.

The provider key comes from the environment (or .env), settings are a
process-wide singleton, and an environment written for an older release of
this project still starts cleanly.
"""

from __future__ import annotations

import pytest
from app import config


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    # .env in the repo root must not leak a real key into these tests
    monkeypatch.setattr(
        config.Settings, "model_config", {**config.Settings.model_config, "env_file": None}
    )
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


def test_the_key_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_local")
    assert config.get_settings().groq_api_key == "gsk_local"


def test_no_key_leaves_the_provider_unconfigured() -> None:
    settings = config.get_settings()
    assert settings.groq_api_key == ""
    assert settings.llm_configured is False


def test_settings_are_built_once_per_process() -> None:
    assert config.get_settings() is config.get_settings()


@pytest.mark.parametrize(
    "name",
    ["STORAGE_BACKEND", "LOCAL_MODE", "USE_S3_INDEX", "S3_BUCKET_DOCS", "GROQ_API_KEY_SSM_PARAM"],
)
def test_settings_from_an_older_release_do_not_break_startup(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """These variables configured a cloud storage backend that no longer
    exists. A .env file written for that release must still start, not fail
    validation on a name it no longer knows."""
    monkeypatch.setenv(name, "aws")
    settings = config.get_settings()
    assert not hasattr(settings, name.lower())
