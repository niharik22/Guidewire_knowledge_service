from dataclasses import dataclass
from pathlib import Path

from .identity import logical_source_path

_SUPPORTED_SUFFIXES = {".md", ".pdf"}


@dataclass(frozen=True)
class SourceDocument:
    path: Path
    product: str
    document_type: str
    logical_path: str


def discover_documents(
    product_root: Path, *, document_type_mapping: dict[str, str]
) -> list[SourceDocument]:
    """Find supported documents at any depth under one product root."""
    root = product_root.resolve()
    documents: list[SourceDocument] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _SUPPORTED_SUFFIXES:
            continue
        relative_path = path.relative_to(root)
        category = relative_path.parts[0]
        document_type = document_type_mapping.get(category)
        if document_type is None:
            raise ValueError(f"No document_type mapping for folder: {category}")
        documents.append(
            SourceDocument(
                path=path,
                product=root.name,
                document_type=document_type,
                logical_path=logical_source_path(root.name, relative_path),
            )
        )
    return documents
