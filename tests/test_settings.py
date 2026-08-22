from knowledge_service.config.settings import Settings


def test_defaults_are_sensible() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.embedding_provider == "fake"
    assert settings.llm_provider == "fake"
    assert settings.synthesis_enabled is True
    assert settings.canonical_documents_root == "canonical-documents"
    assert settings.ocr_text_threshold == 40
    assert settings.document_type_mapping["Config"] == "Config"


def test_reads_provider_selection_and_kill_switch_from_environment(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("SYNTHESIS_ENABLED", "false")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "openai")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@db:5432/knowledge")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.synthesis_enabled is False
    assert settings.embedding_provider == "openai"
    assert settings.database_url == "postgresql+asyncpg://u:p@db:5432/knowledge"
