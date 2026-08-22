from enum import StrEnum


class SearchMode(StrEnum):
    """Retrieval strategy a caller may select for one knowledge query."""

    SEMANTIC = "semantic"
    HYBRID = "hybrid"


DEFAULT_SEARCH_MODE = SearchMode.SEMANTIC
