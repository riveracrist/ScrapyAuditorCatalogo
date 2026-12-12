# Scrapy Catalog Auditor

Acquire catalog HTML once, parse it offline as often as needed, and produce traceable quality audits. Acquisition saves bytes and navigation evidence; parsing extracts text; auditing applies business rules. Python 3.12 is the reference version, with a CI matrix for 3.12, 3.13 and 3.14 on Linux, Windows and macOS. No database server, Pandas, browser or external account is required.

**Delivery status:** dependency resolution, the full offline test suite, the guarded HTML demo, and both limited and complete real crawls have passed. The configured cross-platform CI matrix still requires a GitHub repository and workflow run. See [verification.md](docs/verification.md) for observed results.

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run from this directory:

```sh
uv python install 3.12
python3 scripts/ensure_lock.py
uv sync --locked --dev
uv run --locked catalog-auditor --help
```

On Windows, use `python` in place of `python3`. `ensure_lock.py` checks an existing lockfile or invokes `uv lock` to create a real one. The resolved `uv.lock` is included in the project. CI shares one resolved lock across all nine matrix jobs and publishes it as `resolved-uv-lock`. Once `uv.lock` is committed, CI checks it without updating it.

Python modules can also be run with `uv run --locked python -m catalog_auditor`. Installing dependencies needs package-index access; parsing, auditing, persistence, reporting and the synthetic demo do not.

An actual [HTML report preview](examples/report-preview.html) and [its provenance](examples/README.md) are included. The preview was generated from hand-authored synthetic raw inputs. Live extraction results are recorded separately in [verification.md](docs/verification.md).

## Offline reproduction

```sh
uv run --locked python scripts/offline_demo.py --data-dir data/demo --reports-dir reports/demo
```

This command blocks socket connections and DNS in the process. It creates five **synthetic** HTML documents, runs two parsers with different name selectors against the same acquisition, runs two audits, exports accepted/rejected records, persists both audits to SQLite, checks repeat-import idempotence, and builds two reports. JSON output provides every generated ID and report path.

The controlled fixture has one renamed title element. The first parser uses `.product_main h1`; the second uses `.product_main h1, .product_main h2.book-title`. The observed accepted counts were 2 and 3. Both runs retained their outputs, and all saved document hashes remained unchanged. These assertions concern the synthetic fixture, not the live source.

For an unguarded invocation of the same synthetic pipeline:

```sh
uv run --locked catalog-auditor demo --data-dir data/demo --reports-dir reports/demo
```

## Acquisition and recovery

```sh
uv run --locked catalog-auditor crawl --max-products 10
uv run --locked catalog-auditor inspect --run-id RUN_ID
uv run --locked catalog-auditor recover --run-id RUN_ID --max-products 10
```

Replace uppercase placeholders with IDs printed by commands. Each command prints a JSON result on stdout; diagnostics go to stderr. The homepage supplies category links; each category supplies product links and its own pagination. The global product listing is not also traversed. The product cap counts unique URLs **scheduled**, not successful downloads. Retries do not use new slots, and failures can leave fewer saved products than the cap. Requests already in flight may finish after the cap is reached.

The crawler uses concurrency 2, one-second randomized delay, AutoThrottle, 30-second timeout, two retries, and robots compliance. It is restricted to Books to Scrape. This site's advertised count is not a download count. After verifying a limited run and the selectors against original HTML, a complete traversal is:

```sh
uv run --locked catalog-auditor crawl
```

`inspect` detects pending URLs, malformed journal/manifest lines, missing or corrupt documents, and orphan documents. Recovery creates a fresh run with `parent_run_id`; it never edits the original. It follows known pending URLs, including links discovered but excluded by the original limit. It cannot infer undiscovered pages or claim whole-catalog coverage. A successful recovery remains `limited`.

Saved files contain exactly `response.body` seen by the callback. Scrapy middleware may already have decoded HTTP compression: these are **not** wire-level HTTP captures. Failed HTTP requests are journaled; unsuccessful responses routed to errbacks do not produce product receipts.

## Parse, audit and deliver

```sh
uv run --locked catalog-auditor parse --run-id RUN_ID
uv run --locked catalog-auditor audit --parse-id PARSE_ID --max-age-days 30 --sqlite
uv run --locked catalog-auditor report --audit-id AUDIT_ID
uv run --locked catalog-auditor persist --audit-id AUDIT_ID --sqlite catalog.sqlite3
```

`--data-dir` and `--reports-dir` work before or after each subcommand. `--sqlite` is optional for `audit`; its default filename is `catalog.sqlite3` relative to the data root. Custom SQLite paths must remain within that root. `crawl --recover RUN_ID` is an alias for recovery. Run `COMMAND --help` for all flags.

Parsing validates document paths, recorded size, URL hash and content hash, then reconstructs `HtmlResponse` using the final URL and recorded encoding. One raw record is emitted per processable product document. Missing business fields stay `null`; unusable documents go to a separate error stream. Extraction retains original text and `*_raw` fields. `--name-selector` supports a controlled selector revision without another crawl.

Auditing streams raw input into a temporary local SQLite spool so representative selection does not require loading all products into memory. Records remain traceable to their physical JSONL line, parse, acquisition, manifest entry and HTML document. JSONL prices are exact decimal strings; SQLite stores integer pence. Accepted CSV uses empty cells for nulls and prefixes formula-like strings with an apostrophe. JSONL preserves those strings unchanged.

SQLite is optional delivery storage with five tables: `acquisition_runs`, `documents`, `audit_runs`, `products`, and `issues`. Imports use foreign keys and a transaction. Product identity is `(audit_id, raw_line)`, so rejected products can have no UPC. Reimporting identical content is a no-op; reusing an audit ID for conflicting content fails.

HTML reports are self-contained: CSS and SVG are inline, external resources are unnecessary, scraped text is escaped, and charts have equivalent tables. Regeneration reads saved audit results and never reruns rules. Only derived report files are atomically replaced.

## Quality contract

- Required: valid hexadecimal UPC of length 16, name, category, positive price, GBP currency, source URL, acquisition timestamp and traceability.
- Optional: description, image, rating, availability, stock and reviews. Missing optional values do not reject a record. Invalid present values produce warnings and are excluded from affected indicators.
- Availability/stock disagreement is a warning; both ambiguous values are excluded. Invalid timestamps and dates more than five minutes ahead are critical. Staleness is a warning only when `--max-age-days` is supplied.
- Deduplicate valid UPCs within each source. Choose the fewest critical issues, then fewest warnings, then earliest physical raw line. Exclusive classification uses `duplicate > invalid > warning > valid`. All original issues remain, even for duplicates and invalid representatives.
- Accepted means `valid` or `warning`. Commercial metrics use accepted records and eligible field values. Completeness measures field presence across **all** raw records. Empty denominators serialize as `null` and render as `N/A`.

See [quality-rules.md](docs/quality-rules.md) for codes and [artifacts.md](docs/artifacts.md) for schemas and state handling.

## Exit codes and incomplete results

| Code | Meaning |
| --- | --- |
| 0 | Successful complete stage; expected business rejections are allowed |
| 1 | Operational failure, limited acquisition, partial input/result, or inspection problems |
| 2 | Invalid CLI arguments, IDs or configured paths |

A successful limited crawl intentionally returns 1. Parsing a limited/interrupted/failed acquisition can produce useful results, but its outputs and subsequent audits remain `partial`. Zero product documents never establish an empty catalog. A stage interrupted before final metadata remains `running`; a caught failure becomes `failed`. Consult the metadata before consuming any files. If disk failure prevents even failure metadata from being written, a stage must not be treated as complete.

## Tests and project layout

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

The test fixture blocks sockets and DNS. Tests cover navigation, caps, byte preservation, crash recovery, integrity, encodings, selectors, normalization, dates, exact money, exclusive classification, duplicate representatives, empty sets, output failures, CSV escaping, HTML escaping, confinement, SQLite rollback/idempotence and the complete offline HTML flow. If Scrapy is absent, the two dependent modules explicitly skip; that is a partial test run, not full acceptance. CI explicitly imports Scrapy before testing.

```text
src/catalog_auditor/   acquisition, spider, parser, normalization, audit, delivery, CLI
src/catalog_auditor/fixtures/  explicitly synthetic HTML
tests/                offline unit and integration tests
scripts/              lock bootstrap and guarded offline demo
docs/                 architecture, artifact contract, rules and verification
source_analysis.md    source evidence, selector assumptions and limitations
data/                 generated immutable runs, parses, audits and optional SQLite
reports/              replaceable derived report files grouped by audit ID
```

[Architecture and diagrams](docs/architecture.md) · [Source analysis](source_analysis.md) · [Verification and remaining blockers](docs/verification.md)
