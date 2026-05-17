"""Command-line interface for cortex-docs-sync (v2).

Run via the installed entry point:

    cortex-docs-sync --product XSIAM --max 2 --dry-run

Or as a module without installing:

    python -m cortex_docs_sync --product XSIAM --max 2 --dry-run

v2 changes:
  - --product choices are now driven by ProductRegistry (no hard-coded dict).
  - New --list-products flag prints the full registry table and exits.
  - New --profile <file> flag loads a custom JSON/YAML product registry.
  - New --discover flag: fetches catalog, lists ALL products found (useful for
    spotting new product lines before adding them to the registry).
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Optional

from cortex_docs_sync import __version__
from cortex_docs_sync.client import DEFAULT_USER_AGENT
from cortex_docs_sync.models import ProductRegistry, PublicationFilter
from cortex_docs_sync.sync import run_sync


def build_parser(registry: ProductRegistry) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cortex-docs-sync",
        description=(
            "Incremental local mirror of Cortex documentation via the "
            "official FluidTopics JSON API. Fetches only what changed "
            "upstream since the last run."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  cortex-docs-sync --product XSIAM --max 2 --dry-run\n"
            "  cortex-docs-sync --product XDR XSIAM --output-dir ./cortex_docs\n"
            "  cortex-docs-sync                          # all enabled products\n"
            "  cortex-docs-sync --full --product XSOAR   # force re-fetch\n"
            "  cortex-docs-sync --list-products           # show registry\n"
            "  cortex-docs-sync --discover                # probe live catalog\n"
            "  cortex-docs-sync --profile my_profile.yaml --product AGENTIX\n"
        ),
    )
    p.add_argument(
        "--product", nargs="+",
        choices=registry.short_names,
        default=registry.enabled_short_names,
        metavar="PRODUCT",
        help=(
            f"Which products to sync. Choices: {', '.join(registry.short_names)}. "
            f"Default (enabled products): {', '.join(registry.enabled_short_names)}."
        ),
    )
    p.add_argument(
        "--profile", type=Path, default=None,
        help=(
            "Path to a JSON or YAML product profile that overrides the built-in "
            "registry. See docs/profile_example.yaml for the expected format."
        ),
    )
    p.add_argument(
        "--list-products", action="store_true",
        help="Print the product registry table and exit.",
    )
    p.add_argument(
        "--discover", action="store_true",
        help=(
            "Fetch the live catalog and print every distinct Product label found. "
            "Use this to spot new product lines. Implies --dry-run."
        ),
    )
    p.add_argument(
        "--output-dir", type=Path, default=Path("./cortex_docs"),
        help="Root of the local mirror (default: ./cortex_docs).",
    )
    p.add_argument(
        "--state-file", type=Path, default=None,
        help=(
            "Path to the incremental state file "
            "(default: <output-dir>/.cortex_docs_state.json)."
        ),
    )
    p.add_argument(
        "--full", action="store_true",
        help="Ignore state file — re-fetch every publication that matches the filter.",
    )
    p.add_argument(
        "--dry-run", action="store_true",
        help=(
            "List what would be fetched. The catalog request still runs "
            "(needed to compute the diff); no per-topic content is pulled."
        ),
    )
    p.add_argument(
        "--max", type=int, default=None, dest="max_publications",
        help="Hard cap on the number of publications to fetch (for testing).",
    )
    p.add_argument(
        "--rate-limit", type=float, default=1.0,
        help="Max requests per second to the portal (default: 1.0).",
    )
    p.add_argument(
        "--include-release-notes", action="store_true",
        help=(
            "Include 'Content Update Release Notes' / 'OSS Listings' / "
            "'Analytics Content Releases' (excluded by default)."
        ),
    )
    p.add_argument(
        "--user-agent", type=str, default=DEFAULT_USER_AGENT,
        help="HTTP User-Agent. Override with one that identifies your team.",
    )
    p.add_argument(
        "--base-url", type=str, default=None,
        help="Override the portal base URL (advanced — used for testing).",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="DEBUG-level logging.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _cmd_discover(base_url: Optional[str], user_agent: str) -> int:
    """Fetch the live catalog and print all distinct Product labels."""
    from cortex_docs_sync.client import CortexDocsClient
    client_kwargs: dict = {"user_agent": user_agent}
    if base_url:
        client_kwargs["base_url"] = base_url
    client = CortexDocsClient(**client_kwargs)
    print("Fetching catalog (this may take a few seconds)...")
    catalog = client.list_publications()
    all_labels: set = set()
    for pub in catalog:
        all_labels.update(pub.products)
    print(f"\nFound {len(catalog)} publications with {len(all_labels)} distinct Product labels:\n")
    for label in sorted(all_labels):
        print(f"  {label}")
    return 0


def main(argv: List[str] | None = None) -> int:
    # Two-pass: first check for --profile so we can build the registry before
    # building the full parser (argparse needs choices at construction time).
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--profile", type=Path, default=None)
    pre.add_argument("--list-products", action="store_true")
    pre.add_argument("--discover", action="store_true")
    pre.add_argument("--base-url", type=str, default=None)
    pre.add_argument("--user-agent", type=str, default=DEFAULT_USER_AGENT)
    pre.add_argument("-v", "--verbose", action="store_true")
    pre_args, _ = pre.parse_known_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if pre_args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    registry = (
        ProductRegistry.from_file(pre_args.profile)
        if pre_args.profile
        else ProductRegistry.default()
    )

    if pre_args.list_products:
        print(registry.describe())
        return 0

    if pre_args.discover:
        return _cmd_discover(pre_args.base_url, pre_args.user_agent)

    args = build_parser(registry).parse_args(argv)

    full_products = registry.expand(args.product)

    default_excludes = list(PublicationFilter().exclude_categories)
    if args.include_release_notes:
        default_excludes = [c for c in default_excludes if "Release Notes" not in c]

    pub_filter = PublicationFilter(
        products=full_products,
        exclude_categories=tuple(default_excludes),
    )

    product_dir_map = registry.to_product_dir_map()
    state_file = args.state_file or (args.output_dir / ".cortex_docs_state.json")

    print("== Session configuration ==")
    print(f"  Products:            {args.product} -> {full_products}")
    print(f"  Mode:                {'FULL re-fetch' if args.full else 'incremental'}")
    print(f"  Dry-run:             {args.dry_run}")
    print(f"  Rate limit:          {args.rate_limit} req/s")
    print(f"  Output dir:          {args.output_dir}")
    print(f"  State file:          {state_file}")
    print(f"  Excluded categories: {default_excludes}")
    if args.max_publications:
        print(f"  Max publications:    {args.max_publications}")
    print()

    stats = run_sync(
        output_dir=args.output_dir,
        state_file=state_file,
        pub_filter=pub_filter,
        rate_limit_rps=args.rate_limit,
        user_agent=args.user_agent,
        full_refetch=args.full,
        dry_run=args.dry_run,
        max_publications=args.max_publications,
        product_dir_map=product_dir_map,
        base_url=args.base_url,
    )

    print()
    print("== Summary ==")
    print(f"  In catalog:          {stats.total_in_catalog}")
    print(f"  After filters:       {stats.matched_filter}")
    print(f"  Skipped (unchanged): {stats.skipped_unchanged}")
    print(f"  Fetched:             {stats.fetched}")
    print(f"  Topics total:        {stats.topics_total}")
    print(f"  Bytes written:       {stats.bytes_written:,} "
          f"({stats.bytes_written/1024/1024:.1f} MB)")
    print(f"  Failed:              {stats.failed}")
    if stats.failed_publications:
        for title in stats.failed_publications:
            print(f"    - {title}")
    print(f"  Elapsed:             {stats.elapsed_seconds:.1f}s")

    return 0 if stats.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
