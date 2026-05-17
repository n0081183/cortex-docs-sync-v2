"""cortex-docs-sync v2 — incremental mirror of Cortex documentation."""

from cortex_docs_sync.client import CortexDocsClient, RateLimiter
from cortex_docs_sync.html_assembly import build_publication_html
from cortex_docs_sync.models import (
    IngestStateEntry,
    IngestStats,
    ProductEntry,
    ProductRegistry,
    Publication,
    PublicationFilter,
)
from cortex_docs_sync.state import IncrementalState
from cortex_docs_sync.sync import (
    DEFAULT_PRODUCT_DIR_MAP,
    fetch_publication,
    resolve_output_path,
    run_sync,
)

__version__ = "0.2.0"

__all__ = [
    "CortexDocsClient",
    "RateLimiter",
    "ProductEntry",
    "ProductRegistry",
    "Publication",
    "PublicationFilter",
    "IngestStateEntry",
    "IngestStats",
    "IncrementalState",
    "DEFAULT_PRODUCT_DIR_MAP",
    "build_publication_html",
    "fetch_publication",
    "resolve_output_path",
    "run_sync",
    "__version__",
]
