# Implementation verification

Observed on **2026-12-12 UTC**. Counts below come from executed commands and saved metadata. The real acquisition artifacts are under ignored `data/` and `reports/`; the synthetic preview in `examples/` is a separate fixture.

## Dependencies and offline checks

Terminal `curl -I` requests to PyPI and Books to Scrape both returned HTTP 200. `python3 scripts/ensure_lock.py` resolved 56 packages into `uv.lock`, and `uv sync --locked --dev` installed them. A second `ensure_lock.py` invocation passed its lock check. Scrapy 2.20.0 imported successfully. The terminal's default uv cache and state directories were read-only, so commands used writable temporary `UV_CACHE_DIR` and `UV_PYTHON_INSTALL_DIR` paths.

| Check | Observed result |
| --- | --- |
| `uv run --locked pytest`, Linux Python 3.12.16 | 100 passed, 0 skipped |
| Same suite, Linux Python 3.13.18 | 100 passed, 0 skipped |
| Same suite, Linux Python 3.14.10 | 100 passed, 0 skipped |
| `uv run --locked ruff check .` | Passed |
| `uv run --locked ruff format --check .` | Passed, 28 files formatted |
| `uv run --locked python scripts/offline_demo.py --data-dir data/demo --reports-dir reports/demo` | Passed; 2 accepted before the selector change, 3 after, saved hashes unchanged, SQLite reimport a no-op |

The 14 Scrapy-dependent tests in `test_parser_integration.py` and `test_spider.py` ran in all three Python versions. The offline demo blocks sockets and DNS in its process while processing synthetic HTML.

## Limited real acquisition

`uv run --locked catalog-auditor crawl --max-products 5` created run `run_20261212T004224491390Z_b72d9a8511df`. It returned exit code 1 with the expected `limited` status. The manifest contains 56 saved HTTP 200 documents: 1 homepage, 50 category pages and 5 product pages. The journal reports 580 discovered URLs, 56 scheduled, 56 completed, 524 unscheduled by the cap, and 0 failures. Scrapy requested `robots.txt`; the site returned HTTP 404 with `ROBOTSTXT_OBEY=True`. All saved documents record UTF-8.

The original saved product HTML contains the `.product_main h1`, breadcrumb, description, information table, rating, and carousel elements used by the parser. The five extracted products had correct names, GBP prices, categories, ratings, stock, UPCs and absolute image URLs. A repeated phrase in one description is present in the source HTML. Parse `parse_20261212T004354311370Z_53ade5b74e22` processed all five products with no errors. Audit `audit_20261212T004357682020Z_856d8fccb709` accepted all five, rejected none, and reported no quality or operational issues. Its HTML report was generated under `reports/`. Parse, audit and report commands returned exit code 1 because they retain the limited source status.

The limited run logged one nonfatal Scrapy remote-control error while writing to the terminal's read-only state directory. The full crawl uses a writable `XDG_STATE_HOME`; its remote-control server started successfully.

## Full real acquisition

`uv run --locked catalog-auditor crawl` created `run_20261212T004413894145Z_0bce8d083f48` and exited 0 with status `complete`. Its final metadata reports **1,081 discovered, 1,081 scheduled, 1,081 completed, 1,081 documents saved, 0 failures, 0 pending and 0 unscheduled**. The manifest reconciles to 1 homepage, 80 category pages and 1,000 product pages; every saved document records HTTP 200 and UTF-8. Scrapy received 1,082 responses in total, including the single HTTP 404 for `robots.txt`. `catalog-auditor inspect` found no pending URLs, errors or orphan documents.

Parse `parse_20261212T010634900749Z_d4a6a040e953` processed all 1,000 products with zero errors and status `complete`. Audit `audit_20261212T010659808839Z_6959f8decb1b` accepted all 1,000: 1,000 valid, 0 warning, 0 invalid, 0 duplicate, 0 rejected, 0 quality issues and 0 operational errors. The generated Markdown and HTML reports both record complete status. Field completeness is 100% except optional descriptions, which are present for 998 products (99.8%). The audit's 67 records in category “Add a comment” match the category link in the saved product breadcrumbs; this is source data, not a selector error.

## CI and Git

The workflow defines a dependency job and nine test jobs across Linux, Windows and macOS with Python 3.12, 3.13 and 3.14. The Linux test suite passed locally in all three versions. No remote GitHub repository exists yet, so GitHub Actions cannot be run or claimed as passing. The local Git repository was initialized on branch `main` for the initial commit.
