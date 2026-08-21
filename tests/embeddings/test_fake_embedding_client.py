from knowledge_service.embeddings.fake import FakeEmbeddingClient


async def test_same_text_produces_the_same_vector() -> None:
    client = FakeEmbeddingClient()

    first = await client.embed(["hello world"])
    second = await client.embed(["hello world"])

    assert first == second


async def test_different_text_produces_a_different_vector() -> None:
    client = FakeEmbeddingClient()

    [hello] = await client.embed(["hello"])
    [goodbye] = await client.embed(["goodbye"])

    assert hello != goodbye


async def test_vector_has_the_configured_dimensions() -> None:
    client = FakeEmbeddingClient(dimensions=8)

    [vector] = await client.embed(["anything"])

    assert len(vector) == 8


async def test_embeds_multiple_texts_in_one_call() -> None:
    client = FakeEmbeddingClient()

    vectors = await client.embed(["one", "two", "three"])

    assert len(vectors) == 3
