# cortex-docs-sync

Incremental local mirror of the Palo Alto **Cortex documentation portal**, fed by the official FluidTopics JSON API. Designed as a feeder for downstream pipelines (RAG, search, full-text indexing) that need an up-to-date local copy of the documentation without manually downloading PDFs.

- **Source of truth:** `https://docs-cortex.paloaltonetworks.com/`
- **Output:** one self-contained HTML file per publication, organized by product, ready to be ingested by any document parser (Docling, BeautifulSoup, Unstructured, Markdownify, …).
- **Footprint:** one Python dependency (`requests`), works on Python 3.10+.
- **Politeness:** rate-limited (default 1 req/s), descriptive User-Agent, exponential backoff, retries.

## Why this tool exists

The portal is a single-page application — visiting `https://docs-cortex.paloaltonetworks.com/r/Cortex-XSIAM/Cortex-XSIAM-Documentation` returns a ~3 KB JS shell, not the actual content. Naive HTML scraping is therefore useless. Behind the SPA, however, the portal is FluidTopics 5.1.14, whose JSON API is publicly accessible and **explicitly allowed by the portal's own `robots.txt`**:

```
Allow: /r/*
Allow: /reader/*/*
Allow: /api/khub/documents/*/content
Allow: /sitemap.xml
Allow: /sitemap/structured/*.xml
Allow: /sitemap/unstructured/*.xml
```

This tool talks to that JSON API. No headless browser, no JS execution, no anti-bot evasion. The endpoints used:

| Endpoint | Purpose |
|---|---|
| `GET /api/khub/maps?limit=10000` | Full publication catalog — ~529 entries with metadata, fetched in one request. |
| `GET /api/khub/maps/{id}` | Single publication metadata. |
| `GET /api/khub/maps/{id}/topics` | Flat topic list per publication. |
| `GET /api/khub/maps/{id}/topics/{tid}/content` | Clean HTML fragment per topic. |

## Incremental sync — how it works

The whole point of the tool is to **fetch only what changed upstream** since the last run. The mechanism:

```mermaid
graph LR
    A["GET /api/khub/maps<br/>(1 request, all 529 pubs)"] --> B["For each pub:<br/>compare ft:lastTechChange<br/>vs local state.json"]
    B -->|"unchanged + file exists"| C["SKIP"]
    B -->|"new or changed"| D["GET /topics<br/>+ GET /content per topic"]
    D --> E["Write HTML<br/>+ update state.json"]
```

**Why this matters:**

- The catalog endpoint returns `ft:lastTechChange` (the date of the last real content edit) for every publication in **one HTTP call**.
- After the first full sync, the diff is computed from that single response.
- Subsequent runs typically fetch zero or a handful of publications, instead of all 384 relevant ones.
- The local state file (`.cortex_docs_state.json`) stores `{map_id → diff_key, file_path, …}` and is updated atomically after every successful publication, so an interrupted run resumes cleanly.

A second guard is also applied: if the local HTML file no longer exists on disk (someone deleted it), the publication is re-fetched even if the upstream `diff_key` is unchanged.

For details, see `cortex_docs_sync/state.py:IncrementalState.is_unchanged()`.

## Quick start

```bash
git clone https://github.com/mzalewski87/cortex-docs-sync.git
cd cortex-docs-sync
python3 -m venv .venv
source .venv/bin/activate
pip install -e .

# 1. See what would be fetched (no content downloaded)
cortex-docs-sync --product XSIAM --max 2 --dry-run

# 2. Actually download a small sample (~1-3 minutes)
cortex-docs-sync --product XSIAM --max 2 -v

# 3. Inspect output
ls -la ./cortex_docs/xsiam/
cat ./cortex_docs/.cortex_docs_state.json | python3 -m json.tool | head -30

# 4. Re-run — should report "Skipped: 2"
cortex-docs-sync --product XSIAM --max 2
```

## CLI reference

```
cortex-docs-sync [options]

  --product {XDR,XSIAM,XSOAR,XPANSE} [...]
                          Which products to sync (default: all known).
  --output-dir PATH       Root of the local mirror (default: ./cortex_docs).
  --state-file PATH       Where to keep the diff state
                          (default: <output-dir>/.cortex_docs_state.json).
  --full                  Ignore state file — re-fetch every matching publication.
  --dry-run               List what would be fetched; pulls only the catalog.
  --max N                 Hard cap on publications (testing / sampling).
  --rate-limit RPS        Max requests per second (default: 1.0).
  --include-release-notes Include 'Content Update Release Notes' & friends
                          (excluded by default — noisy, low-value for general RAG).
  --user-agent UA         HTTP User-Agent string. Override per team / deployment.
  --base-url URL          Override portal base URL (testing only).
  -v, --verbose           DEBUG logging.
  --version               Print version and exit.
```

Equivalent module form: `python -m cortex_docs_sync ...`.

## Output structure

```
cortex_docs/
├── .cortex_docs_state.json           ← incremental state (do not commit)
├── xdr/
│   ├── Cortex-XDR-Documentation__GD6sG6FlxDWxAn13_eZuUQ.html
│   ├── Cortex-XDR-Agent-Administrator-Guide__<id>.html
│   └── ...
├── xsiam/
│   └── Cortex-XSIAM-Documentation__<id>.html
├── xsoar/
│   └── ...
└── xpanse/
    └── ...
```

Each HTML file is self-contained: a header carrying the publication's source deep-link, then one `<section>` per topic with its own breadcrumb and topic URL embedded as visible text. Downstream parsers preserve those URLs through chunking, so a RAG answer can cite `https://docs-cortex.paloaltonetworks.com/r/Cortex-XSIAM/...` as the source.

## Integration recipes

### Generic RAG pipeline

Anything that ingests local documents works:

1. Run `cortex-docs-sync --output-dir <your-data-dir>` periodically.
2. Point your existing parser (Docling, Unstructured, LangChain `DirectoryLoader`, …) at `<your-data-dir>/**/*.html`.
3. The state file `<your-data-dir>/.cortex_docs_state.json` is the source of truth for "what we have locally" — your downstream indexer can use it to detect deletions and trigger reindex of just the changed files.

### Integration with a specific RAG project

If your downstream project ingests files via a glob like `data/**/*.pdf`:

1. Sync into the same `data/` directory:
   ```bash
   cortex-docs-sync --output-dir /path/to/your-rag/data
   ```
2. Add `*.html` to the project's ingest glob (one-line config change).
3. Run the project's indexer.

The Product → directory mapping in `cortex_docs_sync/sync.py:DEFAULT_PRODUCT_DIR_MAP` matches a typical layout (`xdr/`, `xsiam/`, `xsoar/`, `xpanse/`); override it via the public `sync()` API if your project uses different conventions.

### Programmatic use (no CLI)

```python
from pathlib import Path
from cortex_docs_sync import PublicationFilter, run_sync

stats = run_sync(
    output_dir=Path("./cortex_docs"),
    state_file=Path("./cortex_docs/.cortex_docs_state.json"),
    pub_filter=PublicationFilter(products=["Cortex XSIAM"]),
    rate_limit_rps=1.5,
    full_refetch=False,
)
print(f"Fetched: {stats.fetched}, skipped: {stats.skipped_unchanged}")
```

### Scheduled sync (cron)

```cron
# Every weekday at 06:30 local time
30 6 * * 1-5  cd /opt/your-rag && /opt/your-rag/.venv/bin/cortex-docs-sync >> logs/cortex_sync.log 2>&1
```

### Scheduled sync (GitHub Actions)

```yaml
name: Cortex docs sync
on:
  schedule:
    - cron: "30 6 * * 1-5"
  workflow_dispatch:

jobs:
  sync:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install cortex-docs-sync
      - run: cortex-docs-sync --output-dir ./cortex_docs
      # Then: trigger your downstream indexer, push to S3, etc.
```

## Performance notes

- The catalog has ~529 publications; ~384 are relevant after the default filter (XDR/XSIAM/XSOAR/XPANSE, no Release Notes / OSS Listings).
- Largest publication ("Cortex XDR 5.x Documentation"): 1244 topics, ~738 k words.
- At the default 1 req/s rate limit, a *first full sync* of all four products can take several hours (mostly waiting on rate limit, not on the server). Subsequent incremental runs typically take seconds-to-minutes.
- Bumping `--rate-limit` to 2-3 req/s is reasonable for a one-off backfill. Stay polite for scheduled jobs.

## Politeness and ethics

- Endpoints used are explicitly allowed by the portal's `robots.txt`. This is the vendor's own delivery contract for documentation, not a workaround.
- Default User-Agent identifies the tool and version. Override it per deployment so the portal team can reach you if anything looks off.
- Single-process rate limiter; conservative defaults; exponential backoff on 5xx and transport errors; no retries on 4xx.
- The tool sends only `GET` requests. It never authenticates and never accesses any URL outside the published API.

## Development

```bash
pip install -e ".[dev]"
pytest                       # unit tests, no network access
pytest --cov=cortex_docs_sync
```

The test suite uses mocks for all HTTP traffic — it runs offline and is suitable for CI.

## Project layout

```
cortex-docs-sync/
├── pyproject.toml
├── README.md
├── LICENSE                                  ← MIT
├── cortex_docs_sync/
│   ├── __init__.py                          ← public API exports
│   ├── __main__.py                          ← `python -m cortex_docs_sync`
│   ├── cli.py                               ← argparse entry point
│   ├── client.py                            ← HTTP client + RateLimiter
│   ├── html_assembly.py                     ← per-publication HTML builder
│   ├── models.py                            ← Publication, IngestStats, PublicationFilter, …
│   ├── state.py                             ← IncrementalState (the diff brain)
│   └── sync.py                              ← orchestration: catalog → diff → fetch → write
└── tests/
    ├── conftest.py
    ├── test_models.py
    ├── test_state.py
    ├── test_html.py
    └── test_sync.py
```

## License

MIT — see `LICENSE`.
