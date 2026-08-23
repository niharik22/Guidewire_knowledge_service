from decimal import Decimal

import pytest
from pydantic import ValidationError

from knowledge_service.config.settings import Settings


def test_defaults_are_sensible() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.embedding_provider == "fake"
    assert settings.llm_provider == "fake"
    assert settings.query_max_input_bytes is None
    assert settings.synthesis_enabled is True
    assert settings.documents_root == "GuidewireCloudDocs"
    assert settings.canonical_documents_root == "canonical-documents"
    assert settings.ocr_text_threshold == 40
    assert settings.document_type_mapping["Config"] == "Config"


def test_query_input_limit_must_be_positive_when_configured() -> None:
    with pytest.raises(ValidationError):
        Settings(query_max_input_bytes=0)


def test_reads_query_input_limit_from_environment(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("QUERY_MAX_INPUT_BYTES", "350")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.query_max_input_bytes == 350


def test_reads_provider_selection_and_kill_switch_from_environment(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("SYNTHESIS_ENABLED", "false")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "openai")
    monkeypatch.setenv("EMBEDDING_LIMITS_ENABLED", "false")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@db:5432/knowledge")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.synthesis_enabled is False
    assert settings.embedding_provider == "openai"
    assert settings.embedding_limits_enabled is False
    assert settings.database_url == "postgresql+asyncpg://u:p@db:5432/knowledge"


def test_rejects_a_cost_ceiling_without_a_complete_rate_card() -> None:
    with pytest.raises(ValidationError, match="cost ceiling requires"):
        Settings(embedding_query_max_estimated_cost_usd=Decimal("0.01"))


def test_reads_a_versioned_embedding_rate_card() -> None:
    settings = Settings(
        embedding_rate_card_version="2026-08-openrouter",
        embedding_input_cost_per_million_tokens_usd=Decimal("0.15"),
        embedding_query_max_estimated_cost_usd=Decimal("0.01"),
    )

    assert settings.embedding_rate_card_version == "2026-08-openrouter"
    assert str(settings.embedding_input_cost_per_million_tokens_usd) == "0.15"


def test_treats_empty_optional_rate_card_environment_values_as_unset(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("EMBEDDING_RATE_CARD_VERSION", "")
    monkeypatch.setenv("EMBEDDING_INPUT_COST_PER_MILLION_TOKENS_USD", "")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.embedding_rate_card_version is None
    assert settings.embedding_input_cost_per_million_tokens_usd is None


def test_generation_limits_default_to_audit_only() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.generation_limits_enabled is False
    assert settings.generation_max_estimated_cost_usd is None


def test_rejects_an_enabled_generation_cost_ceiling_without_a_complete_rate_card() -> None:
    with pytest.raises(ValidationError, match="generation cost ceiling requires"):
        Settings(generation_limits_enabled=True, generation_max_estimated_cost_usd=Decimal("0.01"))


def test_accepts_a_complete_generation_rate_card_and_cost_ceiling() -> None:
    settings = Settings(
        generation_limits_enabled=True,
        generation_rate_card_version="2026-08-openrouter",
        generation_input_cost_per_million_tokens_usd=Decimal("0.15"),
        generation_output_cost_per_million_tokens_usd=Decimal("0.60"),
        generation_max_estimated_cost_usd=Decimal("0.01"),
    )

    assert settings.generation_rate_card_version == "2026-08-openrouter"
