"""Dataclasses for publications, filters, state entries, and run statistics.

v2 change: ProductRegistry replaces the hard-coded SHORT_TO_FULL_PRODUCT /
DEFAULT_PRODUCT_DIR_MAP dicts scattered across cli.py and sync.py.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

CORTEX_BASE_URL = "https://docs-cortex.paloaltonetworks.com"


# ---------------------------------------------------------------------------
# ProductRegistry
# ---------------------------------------------------------------------------

@dataclass
class ProductEntry:
    short_name: str
    full_labels: List[str]
    output_dir: str
    enabled: bool = True


_BUILTIN_ENTRIES: List[ProductEntry] = [
    ProductEntry("XDR",           ["Cortex XDR", "Cortex XDR Agent"], "xdr"),
    ProductEntry("XSIAM",         ["Cortex XSIAM"],                   "xsiam"),
    ProductEntry("XSOAR",         ["Cortex XSOAR"],                   "xsoar"),
    ProductEntry("XPANSE",        ["Cortex XPANSE"],                  "xpanse"),
    # v2: previously missing product lines
    ProductEntry("AGENTIX",       ["Cortex AgentiX"],                 "agentix"),
    ProductEntry("CLOUD",         ["Cortex Cloud",
                                   "Cortex Cloud Runtime Security"],  "cortex_cloud"),
    ProductEntry("CDL",           ["Cortex Data Lake"],               "cdl"),
    ProductEntry("AIR",           ["Cortex AI Runtime"],              "air"),
]


class ProductRegistry:
    """Central registry: short CLI alias <-> FluidTopics labels <-> output dir."""

    def __init__(self, entries: List[ProductEntry]) -> None:
        self._entries: Dict[str, ProductEntry] = {
            e.short_name.upper(): e for e in entries
        }

    # ── Factories ────────────────────────────────────────────────────────────

    @classmethod
    def default(cls) -> "ProductRegistry":
        return cls(list(_BUILTIN_ENTRIES))

    @classmethod
    def from_dict(cls, data: dict) -> "ProductRegistry":
        entries: List[ProductEntry] = []
        for item in data.get("products", []):
            entries.append(ProductEntry(
                short_name=item["short_name"],
                full_labels=item["full_labels"],
                output_dir=item["output_dir"],
                enabled=item.get("enabled", True),
            ))
        return cls(entries)

    @classmethod
    def from_file(cls, path: Path) -> "ProductRegistry":
        path = Path(path)
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".yaml", ".yml"):
            try:
                import yaml  # type: ignore
                data = yaml.safe_load(text)
            except ImportError as exc:
                raise ImportError(
                    "pyyaml is required to load YAML profiles. "
                    "Install it with:  pip install pyyaml"
                ) from exc
        else:
            data = json.loads(text)
        return cls.from_dict(data)

    # ── Queries ──────────────────────────────────────────────────────────────

    @property
    def short_names(self) -> List[str]:
        return sorted(self._entries)

    @property
    def enabled_short_names(self) -> List[str]:
        return sorted(k for k, e in self._entries.items() if e.enabled)

    def expand(self, short_names: Sequence[str]) -> List[str]:
        labels: List[str] = []
        for name in short_names:
            entry = self._entries.get(name.upper())
            if entry:
                labels.extend(entry.full_labels)
        return labels

    def to_product_dir_map(self) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for entry in self._entries.values():
            for label in entry.full_labels:
                result[label] = entry.output_dir
        return result

    def get(self, short_name: str) -> Optional[ProductEntry]:
        return self._entries.get(short_name.upper())

    def describe(self) -> str:
        lines = [
            f"{'SHORT':<16} {'ENABLED':<8} {'DIR':<20} FULL LABELS",
            "-" * 70,
        ]
        for name in self.short_names:
            e = self._entries[name]
            labels = ", ".join(e.full_labels)
            lines.append(
                f"{e.short_name:<16} {'yes' if e.enabled else 'no':<8} "
                f"{e.output_dir:<20} {labels}"
            )
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Publication
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Publication:
    map_id: str
    title: str
    products: List[str]
    category: Optional[str]
    version: Optional[str]
    last_edition: Optional[str]
    last_tech_change: Optional[str]
    word_count: Optional[int]
    pretty_url: str

    @property
    def reader_url(self) -> str:
        return f"/r/{self.pretty_url}" if self.pretty_url else ""

    @property
    def absolute_reader_url(self) -> str:
        return f"{CORTEX_BASE_URL}{self.reader_url}"

    @property
    def diff_key(self) -> str:
        return self.last_tech_change or self.last_edition or ""


@dataclass
class IngestStateEntry:
    map_id: str
    title: str
    diff_key: str
    last_edition: str
    file_path: str
    fetched_at: str
    topic_count: int


@dataclass
class IngestStats:
    total_in_catalog: int = 0
    matched_filter: int = 0
    skipped_unchanged: int = 0
    fetched: int = 0
    failed: int = 0
    topics_total: int = 0
    bytes_written: int = 0
    elapsed_seconds: float = 0.0
    failed_publications: List[str] = field(default_factory=list)


@dataclass
class PublicationFilter:
    products: Optional[Sequence[str]] = None
    categories: Optional[Sequence[str]] = None
    exclude_categories: Sequence[str] = (
        "Content Update Release Notes",
        "OSS Listings",
        "Analytics Content Releases",
    )
    min_word_count: Optional[int] = 100

    def matches(self, pub: Publication) -> bool:
        if self.products and not any(p in self.products for p in pub.products):
            return False
        if self.categories and pub.category not in self.categories:
            return False
        if self.exclude_categories and pub.category in self.exclude_categories:
            return False
        if self.min_word_count and pub.word_count is not None:
            if pub.word_count < self.min_word_count:
                return False
        return True
