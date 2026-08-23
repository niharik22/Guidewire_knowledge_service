"""Stable identities for source documents and their chunks.

These identities deliberately exclude a machine-specific absolute path so a
Postgres dump can move between a CLI host and a Docker-mounted deployment.
"""

import hashlib
from pathlib import Path, PurePath


def logical_source_path(product: str, relative_source_path: Path) -> str:
    """Return the portable source identifier for a path below a product root."""
    if relative_source_path.is_absolute() or not relative_source_path.parts:
        raise ValueError("relative_source_path must be a non-empty relative path")
    return f"{product}/{relative_source_path.as_posix()}"


def document_id_for(logical_path: str) -> str:
    return hashlib.sha256(logical_path.encode()).hexdigest()


def chunk_id_for(document_id: str, page: int, chunk_index: int) -> str:
    return hashlib.sha256(f"{document_id}:{page}:{chunk_index}".encode()).hexdigest()


def logical_path_from_legacy_source_path(product: str, source_path: str) -> str | None:
    """Translate an old absolute source path into its portable product-relative form."""
    parts = PurePath(source_path).parts
    try:
        product_index = parts.index(product)
    except ValueError:
        return None
    relative_parts = parts[product_index + 1 :]
    if not relative_parts:
        return None
    return logical_source_path(product, Path(*relative_parts))
