from knowledge_service.config.settings import Settings
from knowledge_service.embeddings.space import EmbeddingSpace, active_embedding_space


def test_embedding_space_uses_a_stable_model_specific_vector_table() -> None:
    space = EmbeddingSpace(
        provider="openrouter",
        model="liquid/lfm-2.5-embedding-350m:free",
        dimensions=1024,
    )

    assert space.table_name == "knowledge_vectors_openrouter_lfm_2_5_embeddi_1024_80bbbebf6c"


def test_embedding_spaces_with_a_different_model_or_dimensions_never_share_a_table() -> None:
    openrouter = EmbeddingSpace("openrouter", "liquid/lfm-2.5-embedding-350m:free", 1024)
    openai = EmbeddingSpace("openai", "text-embedding-3-small", 1536)
    resized = EmbeddingSpace("openrouter", "liquid/lfm-2.5-embedding-350m:free", 768)

    assert len({openrouter.table_name, openai.table_name, resized.table_name}) == 3


def test_active_embedding_space_uses_the_configured_openrouter_model() -> None:
    settings = Settings(
        embedding_provider="openrouter",
        openrouter_embedding_model="liquid/lfm-2.5-embedding-350m:free",
        embedding_dimensions=1024,
    )

    space = active_embedding_space(settings)

    assert space == EmbeddingSpace(
        provider="openrouter",
        model="liquid/lfm-2.5-embedding-350m:free",
        dimensions=1024,
    )
