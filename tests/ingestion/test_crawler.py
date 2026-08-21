from pathlib import Path

from knowledge_service.ingestion.crawler import discover_documents


def test_discover_documents_recurses_and_resolves_types_from_the_mapping(tmp_path: Path) -> None:
    product_root = tmp_path / "PolicyCenter"
    (product_root / "Config" / "Schema Editor").mkdir(parents=True)
    (product_root / "Integ").mkdir()
    (product_root / "Config" / "ConfigGuide.pdf").touch()
    (product_root / "Config" / "Schema Editor" / "extensions.md").touch()
    (product_root / "Integ" / "IntegrationGuide.pdf").touch()

    documents = discover_documents(
        product_root,
        document_type_mapping={"Config": "configuration", "Integ": "integration"},
    )

    assert [(document.path.name, document.product, document.document_type) for document in documents] == [
        ("ConfigGuide.pdf", "PolicyCenter", "configuration"),
        ("extensions.md", "PolicyCenter", "configuration"),
        ("IntegrationGuide.pdf", "PolicyCenter", "integration"),
    ]
