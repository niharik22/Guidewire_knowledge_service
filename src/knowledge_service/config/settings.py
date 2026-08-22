from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from .document_types import default_document_type_mapping


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge"

    embedding_provider: str = "fake"
    embedding_dimensions: int = 16
    openai_api_key: str | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    openrouter_api_key: str | None = None
    openrouter_embedding_model: str = "liquid/lfm-2.5-embedding-350m:free"

    llm_provider: str = "fake"

    synthesis_enabled: bool = True

    canonical_documents_root: str = "canonical-documents"
    ocr_text_threshold: int = 40
    document_type_mapping: dict[str, str] = Field(default_factory=default_document_type_mapping)

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
