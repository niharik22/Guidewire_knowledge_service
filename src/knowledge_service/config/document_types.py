import json
from importlib.resources import files


def default_document_type_mapping() -> dict[str, str]:
    """Load the folder-name mapping used by product corpus ingestion."""
    mapping_path = files("knowledge_service.config").joinpath("document_types.json")
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    return {str(folder): str(document_type) for folder, document_type in mapping.items()}
