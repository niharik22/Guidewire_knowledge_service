from functools import lru_cache
from decimal import Decimal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .document_types import default_document_type_mapping


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge"

    embedding_provider: str = "fake"
    embedding_dimensions: int = 16
    openai_api_key: str | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    openrouter_api_key: str | None = None
    openrouter_embedding_model: str = "liquid/lfm-2.5-embedding-350m:free"

    # Server-owned audit and budget controls. Request payloads cannot override these values.
    embedding_query_max_input_tokens: int = 4096
    embedding_query_max_calls: int = 1
    embedding_ingestion_max_input_tokens: int = 100_000_000
    embedding_ingestion_max_calls: int = 100_000
    embedding_limits_enabled: bool = True
    embedding_rate_card_version: str | None = None
    embedding_input_cost_per_million_tokens_usd: Decimal | None = None
    embedding_query_max_estimated_cost_usd: Decimal | None = None
    embedding_ingestion_max_estimated_cost_usd: Decimal | None = None
    # Optional server-owned tightening override for one query's hard embedding input ceiling.
    # The configured adapter's declared ceiling always wins when it is smaller.
    query_max_input_bytes: int | None = Field(default=None, gt=0)

    llm_provider: str = "fake"
    openai_llm_model: str = "gpt-4o-mini"
    openrouter_llm_model: str = "meta-llama/llama-3.1-8b-instruct:free"
    anthropic_api_key: str | None = None
    anthropic_llm_model: str = "claude-3-5-haiku-20241022"
    azure_openai_api_key: str | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_deployment: str | None = None
    azure_openai_api_version: str = "2024-10-21"

    synthesis_enabled: bool = True
    # Safety ceiling on synthesis output length, not a target length: `answer` is consumed
    # downstream by another LLM in the larger application, which can need full implementation
    # detail rather than a short summary.
    synthesis_max_output_tokens: int = 4096
    # Application-level deadline for one synthesis call. This bounds provider stalls even when
    # an adapter's own client timeout is absent or longer than the HTTP request budget.
    synthesis_timeout_seconds: float = Field(default=60, gt=0)
    # Optional per-call synthesis cost ceiling. Output and timeout limits above always apply;
    # this switch only controls whether the configured monetary preflight is enforced.
    generation_limits_enabled: bool = False
    generation_rate_card_version: str | None = None
    generation_input_cost_per_million_tokens_usd: Decimal | None = None
    generation_output_cost_per_million_tokens_usd: Decimal | None = None
    generation_max_estimated_cost_usd: Decimal | None = None

    documents_root: str = "GuidewireCloudDocs"
    canonical_documents_root: str = "canonical-documents"
    ocr_text_threshold: int = 40
    document_type_mapping: dict[str, str] = Field(default_factory=default_document_type_mapping)

    log_level: str = "INFO"

    @model_validator(mode="after")
    def validate_cost_controls(self) -> "Settings":
        has_rate_card = (
            self.embedding_rate_card_version is not None
            and self.embedding_input_cost_per_million_tokens_usd is not None
        )
        has_cost_ceiling = (
            self.embedding_query_max_estimated_cost_usd is not None
            or self.embedding_ingestion_max_estimated_cost_usd is not None
        )
        if has_cost_ceiling and not has_rate_card:
            raise ValueError(
                "An embedding cost ceiling requires EMBEDDING_RATE_CARD_VERSION and "
                "EMBEDDING_INPUT_COST_PER_MILLION_TOKENS_USD."
            )
        if (self.embedding_rate_card_version is None) != (
            self.embedding_input_cost_per_million_tokens_usd is None
        ):
            raise ValueError(
                "EMBEDDING_RATE_CARD_VERSION and EMBEDDING_INPUT_COST_PER_MILLION_TOKENS_USD "
                "must be configured together."
            )
        generation_has_rate_card = (
            self.generation_rate_card_version is not None
            and self.generation_input_cost_per_million_tokens_usd is not None
            and self.generation_output_cost_per_million_tokens_usd is not None
        )
        generation_rate_card_values = (
            self.generation_rate_card_version,
            self.generation_input_cost_per_million_tokens_usd,
            self.generation_output_cost_per_million_tokens_usd,
        )
        if any(value is not None for value in generation_rate_card_values) and not generation_has_rate_card:
            raise ValueError(
                "GENERATION_RATE_CARD_VERSION, GENERATION_INPUT_COST_PER_MILLION_TOKENS_USD, "
                "and GENERATION_OUTPUT_COST_PER_MILLION_TOKENS_USD must be configured together."
            )
        if (
            self.generation_limits_enabled
            and self.generation_max_estimated_cost_usd is not None
            and not generation_has_rate_card
        ):
            raise ValueError(
                "A generation cost ceiling requires GENERATION_RATE_CARD_VERSION, "
                "GENERATION_INPUT_COST_PER_MILLION_TOKENS_USD, and "
                "GENERATION_OUTPUT_COST_PER_MILLION_TOKENS_USD."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
