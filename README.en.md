[English](README.en.md) | [Español](README.md)

# Scrapy Catalog Auditor

[![CI](https://github.com/riveracrist/ScrapyAuditorCatalogo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/riveracrist/ScrapyAuditorCatalogo/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB)](https://www.python.org/)
[![Scrapy >=2.13,<3](https://img.shields.io/badge/Scrapy-%3E%3D2.13%2C%3C3-60A839)](https://scrapy.org/)

A command-line tool for acquiring the [Books to Scrape](https://books.toscrape.com/) demo catalog, saving its pages, and analyzing them reproducibly. The project separates web navigation, offline extraction, and quality auditing so that the data and every decision can be traced back to the source HTML document.

## Table of Contents

- [Web Scraping and Architecture](#web-scraping-and-architecture)
- [Quick Start](#quick-start)
- [Features](#features)
- [Technologies](#technologies)
- [Prerequisites](#prerequisites)
- [Installation and Configuration](#installation-and-configuration)
- [Running](#running)
- [Usage Examples](#usage-examples)
- [Generated Files](#generated-files)
- [Project Structure](#project-structure)
- [Demo](#demo)
- [Testing and Quality](#testing-and-quality)
- [Contributing](#contributing)
- [Academic Context](#academic-context)

## Web Scraping and Architecture

Web scraping automates the collection of information available on websites. In business, it can support market research, price and availability monitoring, catalog aggregation, and trend analysis. Automating collection reduces manual work and can provide more frequent data for analysis and decision-making.

This project separates acquisition—the spider's job—from parsing. The spider navigates the site and preserves page HTML as acquisition evidence; the parser later works offline on those saved files. If selectors or extraction rules change, the same documents can be processed again without running the spider another time. This saves network traffic and time, avoids depending on the site remaining unchanged, and makes results reproducible and traceable.

For acquisition, the project uses [Scrapy](https://scrapy.org/), a Python framework designed for efficient website crawling and data extraction. Its engine coordinates requests and responses; its scheduler, configurable concurrent downloads, CSS and XPath selectors, and extensible middleware support controlled crawlers that can adapt to different navigation flows. This project applies those capabilities to the Books to Scrape practice catalog and saves pages so parsing and auditing can be repeated independently of the network.

```mermaid
flowchart LR
    Spider["Spider (Scrapy)"] --> Saved["Saved HTML and manifest"]
    Saved --> Parser["Offline parser"]
    Parser --> Raw["JSONL records"]
    Raw --> Audit["Audit"]
    Audit --> Reports["HTML and Markdown reports"]
    Audit --> SQLite["Optional SQLite"]
```

> Books to Scrape is a practice site. Its prices and ratings are demo data, not real commercial information.

## Quick Start

After installing [uv](https://docs.astral.sh/uv/getting-started/installation/), set up the environment and run the synthetic demo:

```sh
uv python install 3.12
uv sync --locked --dev
uv run --locked python scripts/offline_demo.py --data-dir data/demo --reports-dir reports/demo
```

The demo processes local fixtures and blocks network connections. It generates sample reports under `reports/demo/`.

![Preview of the synthetic English report](examples/report-preview.png)

[Open the English HTML report](examples/report-preview.html) · [View the sample evidence](examples/README.md)

## Features

- **Scrapy acquisition:** navigates from the home page to categories, paginated pages, and products; restricts requests to Books to Scrape and records pages, a manifest, a navigation log, and errors.
- **Run recovery:** lets you inspect pending items and orphaned documents, then continue known URLs in a new acquisition linked to the previous one.
- **Offline parsing:** extracts title, UPC, category, description, prices and taxes, availability, rating, reviews, and image data from saved HTML. It can be repeated with a different name selector without crawling the site again.
- **Reproducible auditing:** normalizes and validates fields, detects issues and duplicates, preserves accepted and rejected records, and calculates metrics using valid values.
- **Bilingual reports:** generates HTML reports in English and Spanish, as well as Markdown summaries. The HTML includes category search and pagination, overall and per-category price statistics, and links to books at the extremes.
- **Optional persistence:** imports audit results into a local SQLite database in an idempotent transaction.
- **Traceability and integrity:** uses per-stage identifiers, input and output hashes, and status metadata to link each record to its acquisition and original document.
- **Offline demo workflow:** runs synthetic fixtures and blocks sockets and DNS resolution during the protected demo.

## Technologies

| Technology | Use |
| --- | --- |
| Python 3.12 or later | Language and minimum project version |
| [Scrapy](https://scrapy.org/) (`>=2.13,<3`) | Acquisition and reconstruction of HTML responses |
| SQLite (standard library) | Temporary audit spool and optional local persistence |
| JSON / JSONL / CSV | Acquisition, parsing, auditing, and export artifacts |
| Embedded HTML, CSS, and JavaScript | Self-contained reports with search and pagination |
| [uv](https://docs.astral.sh/uv/) | Reproducible environment, resolution, and installation from `uv.lock` |
| pytest and Ruff | Tests, linting, and code formatting |
| GitHub Actions | CI on Linux, Windows, and macOS with Python 3.12, 3.13, and 3.14 |

The Scrapy version resolved in the lockfile is 2.20.0. The project does not require a database server, Pandas, a browser, or an external account.

## Prerequisites

- Python **3.12 or later**. `.python-version` selects 3.12 as the baseline.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) to create the environment and install dependencies.
- Internet access to install packages and run a new acquisition. Parsing, auditing, reports, persistence, and the synthetic demo work with local artifacts.

## Installation and Configuration

From the repository root:

```sh
uv python install 3.12
uv sync --locked --dev
uv run --locked catalog-auditor --help
```

`uv.lock` is versioned to pin resolved dependencies. `uv sync --locked --dev` installs the project and its development tools without modifying the lockfile. You do not need to run `scripts/ensure_lock.py` for a normal clone: that script validates the existing lockfile and creates it only if it is missing.

On Windows, examples using `python3` can be run with `python`; `uv run` commands do not need this change.

## Running

The CLI separates the workflow into stages. Commands print a JSON object with the generated identifier and status; use those identifiers in the next stage.

### Acquire Pages

```sh
uv run --locked catalog-auditor crawl --max-products 10
uv run --locked catalog-auditor crawl
```

The first form limits the number of unique product URLs scheduled. The second starts an acquisition with no configured limit. New acquisitions require a connection to the site. The `--max-products` option requires a positive integer.

### Inspect or Recover an Acquisition

```sh
uv run --locked catalog-auditor inspect --run-id RUN_ID
uv run --locked catalog-auditor recover --run-id RUN_ID --max-products 10
```

`inspect` reports pending items, errors, and inconsistencies. `recover` creates a new acquisition linked to `RUN_ID` and follows known URLs that remained pending. It does not modify the original run.

You can also use `crawl --recover RUN_ID` as a recovery alias.

### Parse Saved HTML

```sh
uv run --locked catalog-auditor parse --run-id RUN_ID
uv run --locked catalog-auditor parse --run-id RUN_ID --name-selector '.product_main h1'
```

Parsing is local and does not start any requests. The default name selector is `.product_main h1`.

### Audit and Generate Reports

```sh
uv run --locked catalog-auditor audit --parse-id PARSE_ID
uv run --locked catalog-auditor report --audit-id AUDIT_ID
```

The report is generated in `reports/AUDIT_ID/`, with the files `report.html`, `report.es.html`, `report.md`, and `report.es.md`. The HTML files are self-contained and can be opened directly in a browser.

The audit can limit the accepted age and import results into SQLite:

```sh
uv run --locked catalog-auditor audit --parse-id PARSE_ID --max-age-days 30 --sqlite
```

### Persist Results to SQLite

```sh
uv run --locked catalog-auditor persist --audit-id AUDIT_ID --sqlite catalog.sqlite3
```

SQLite is optional. The path must remain within `--data-dir`. To have the audit import results automatically when it finishes, use `audit --sqlite`.

### Working Directories

By default, data is saved under `data/` and reports under `reports/`. The `--data-dir` and `--reports-dir` options can be placed before or after the subcommand:

```sh
uv run --locked catalog-auditor --data-dir workspace/data crawl --max-products 10
uv run --locked catalog-auditor parse --run-id RUN_ID --data-dir workspace/data
uv run --locked catalog-auditor report --audit-id AUDIT_ID --data-dir workspace/data --reports-dir workspace/reports
```

Replace `RUN_ID`, `PARSE_ID`, and `AUDIT_ID` with the values returned by the previous commands. Identifiers and paths are validated; SQLite cannot be written outside the configured data root.

## Usage Examples

### Complete Pipeline

```sh
# Acquisition (requires network access)
uv run --locked catalog-auditor crawl

# Copy RUN_ID from the previous output
uv run --locked catalog-auditor parse --run-id RUN_ID

# Copy PARSE_ID from the previous output
uv run --locked catalog-auditor audit --parse-id PARSE_ID --sqlite

# Copy AUDIT_ID from the previous output
uv run --locked catalog-auditor report --audit-id AUDIT_ID
```

### Synthetic Offline Pipeline

```sh
uv run --locked python scripts/offline_demo.py --data-dir data/demo --reports-dir reports/demo
```

The protected demo blocks socket connections and DNS resolution in the process, creates synthetic HTML documents, runs parsing and audits with different selectors, exports results, verifies a repeated SQLite import, and generates reports. It does not crawl Books to Scrape.

To display help for a stage:

```sh
uv run --locked catalog-auditor crawl --help
uv run --locked catalog-auditor parse --help
uv run --locked catalog-auditor audit --help
```

Exit codes are `0` for a completed stage, `1` for partial results, a limited acquisition, or operational failures, and `2` for invalid arguments, identifiers, or paths. A limited crawl returns `1` by design; inspect the output JSON and metadata to determine the actual status.

## Generated Files

The `data/` and `reports/` directories and local SQLite databases are ignored by Git. They are generated when running the project and are not needed to install it from a clean clone.

```text
data/
├── runs/RUN_ID/       # HTML, manifest, log, errors, and acquisition metadata
├── parses/PARSE_ID/   # raw.jsonl, errors, and parsing metadata
├── audits/AUDIT_ID/   # records, accepted/rejected items, issues, metrics, and metadata
└── catalog.sqlite3    # optional

reports/AUDIT_ID/
├── report.html
├── report.es.html
├── report.md
├── report.es.md
└── report.json        # generation receipt and hashes
```

Prices are preserved as exact decimal strings in JSONL; SQLite stores the normalized price in pence. CSV export neutralizes values that could be interpreted as formulas.

## Project Structure

```text
.
├── .github/workflows/ci.yml    # CI matrix for 3 operating systems and 3 Python versions
├── docs/                       # architecture, contracts, rules, and verification
├── examples/                   # sample report and synthetic-origin evidence
├── scripts/                    # lockfile check and offline demo
├── src/catalog_auditor/        # CLI, acquisition, parsing, auditing, and reports
│   └── fixtures/               # synthetic HTML for the demo and tests
├── tests/                      # offline unit and integration tests
├── pyproject.toml              # metadata, dependencies, and tool configuration
├── uv.lock                     # resolved dependencies
└── .gitignore                  # excluded environments, artifacts, and local outputs
```

Main modules: `spider.py` acquires pages; `acquisition.py` persists and exposes the state for inspection; `parser.py` extracts fields from saved HTML; `normalize.py` defines normalization and rules; `audit.py` produces classifications and metrics; `database.py` imports into SQLite; `report.py` generates reports; `cli.py` connects the stages.

## Demo

The repository includes a [sample HTML report](examples/report-preview.html) and [evidence of its provenance](examples/README.md). The example uses four synthetic records written for the test; it is not the result of a crawl or of running the parser on site pages.

CI runs the tests and the complete demo on Ubuntu with Python 3.12. The matrix is configured for Linux, Windows, and macOS with Python 3.12, 3.13, and 3.14. Documented local verification results are in [docs/verification.md](docs/verification.md); that document states that the remote matrix requires running GitHub Actions in a remote repository.

## Testing and Quality

Install the development dependencies with `uv sync --locked --dev` and run:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

The tests block sockets and DNS. They cover navigation, limits, integrity and recovery, HTML parsing and encodings, selectors, normalization, quality rules, export, HTML/CSV security, and SQLite persistence.

The CI defined in `.github/workflows/ci.yml` runs these checks across nine operating system and Python combinations. It runs the synthetic demo once on Ubuntu/Python 3.12 and retains results as artifacts.

## Contributing

1. Create a branch for the change.
2. Keep tests offline; use synthetic fixtures for new cases.
3. Run Ruff and pytest using the commands in [Testing and Quality](#testing-and-quality).
4. Describe the observed behavior and any changes to the artifact contract or rules.
5. Open a pull request with the purpose of the change and verification results.

## Academic Context

This project is an academic exercise.
