# Source analysis: Books to Scrape

Research and live verification: **2026-12-11–12 UTC**. Source identifier: `books.toscrape.com`.

## Evidence and boundaries

The [homepage](https://books.toscrape.com/) was readable through the browser research tool. Its rendered content listed categories, advertised 1,000 results, and showed “Page 1 of 50.” Those are advertised counts, not evidence that this implementation acquired that many records. The site describes itself as a scraping demonstration and says prices and ratings are randomly assigned.

The rendered [A Light in the Attic detail page](https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html) exposed a title, description, image link, UPC `a897fe39b1053632`, prices of GBP 51.77 including and excluding tax, zero tax, availability of 22, and zero reviews. The category is available in site navigation/breadcrumb markup in the intended extraction model; original markup was not obtainable here.

The original implementation session had no terminal socket access. On 2026-12-12 UTC, terminal `curl -I` requests to both PyPI and Books to Scrape returned HTTP 200. The limited Scrapy run requested [robots.txt](https://books.toscrape.com/robots.txt), received HTTP 404, and retained `ROBOTSTXT_OBEY=True`.

The limited real acquisition `run_20261212T004224491390Z_b72d9a8511df` saved 56 original callback bodies: the homepage, 50 category pages, and five product pages. Its manifest records HTTP 200 and UTF-8 for all 56 documents. The five products parsed and audited successfully with no extraction or quality errors. Real acquisition artifacts live under ignored `data/`; bundled HTML fixtures remain synthetic.

The uncapped acquisition `run_20261212T004413894145Z_0bce8d083f48` closed with status `complete`: 1,081 discovered, scheduled, completed and saved URLs, comprising 1 homepage, 80 category pages and 1,000 product pages. There were zero failures and zero pending URLs. All saved documents have HTTP 200 and UTF-8 in the manifest. The 1,000 product pages parsed without errors and all 1,000 passed the quality audit. Two products lack optional descriptions. The category label “Add a comment” looks unusual but is a genuine category link in the saved product breadcrumb.

## Selector hypotheses

These selectors are implemented and covered by synthetic tests. The limited acquisition also validated them against five downloaded product pages and the site's category navigation.

| Purpose | Selector or method |
| --- | --- |
| Category discovery | `.side_categories a::attr(href)`, restricted to `/catalogue/category/books/` |
| Product links | `article.product_pod h3 a::attr(href)` |
| Category pagination | `li.next a::attr(href)`, restricted to category paths |
| Product structural check | `article.product_page` |
| Full name | `.product_main h1` |
| Category | `.breadcrumb li:nth-last-child(2) a` |
| Description | `#product_description + p`, all descendant text |
| UPC and commercial text | `table.table-striped tr`, keyed by the `th` label; `td` text preserved |
| Rating raw value | `.product_main .star-rating::attr(class)` |
| Image | `.carousel img::attr(src)`, resolved against the response's final URL |

The crawler uses only navigation selectors and page-shape checks. All business selectors are confined to `parser.py`. If the site changes a title selector, saved documents can be parsed again; if navigation changes, a new acquisition may be necessary.

## Encoding and byte provenance

The crawler saves the exact `response.body` bytes presented to its callback. The manifest records Scrapy's resolved encoding, content type, HTTP status, final URL, retry count, size and SHA-256. The offline parser constructs `HtmlResponse(url=final_url, body=saved_bytes, encoding=recorded_encoding)` after validating integrity. Image references resolve against that final URL.

These are callback bodies, potentially after HTTP decompression by middleware. They are not a packet capture, a preserved TLS exchange or the raw compressed HTTP transfer. Synthetic UTF-8 and Windows-1252 tests cover the reconstruction contract. All 56 documents in the limited live acquisition were recorded as UTF-8; extracted GBP symbols, names, categories, and resolved image URLs matched the saved pages. One product description repeats a phrase in the source HTML itself; the parser preserved it.

## Live verification procedure

1. Resolve and retain `uv.lock`; install the dependencies and run the offline test suite first.
2. Run `catalog-auditor crawl --max-products 5` and retain its run ID. A limited run returns exit code 1 by contract.
3. Inspect `run.json`, journal, errors and actual manifest counts. Confirm robots handling from crawler logs.
4. Compare the saved original HTML with the selectors above. Verify extracted names, accented text, currency symbols and resolved image URLs against those saved bytes.
5. Parse, audit and report the limited acquisition. Preserve failures and revise selectors/configuration in a new parse when appropriate.
6. After the limited check succeeds, perform an uncapped acquisition. Report actual discovered, scheduled, saved and failed counts, and retain any limitation in the run status.

All six steps passed on 2026-12-12 UTC. [verification.md](docs/verification.md) records the IDs and final counts.

## Implementation documentation consulted

Current documentation was retrieved through Context7 before Scrapy implementation:

- [Scrapy spider lifecycle and async start](https://docs.scrapy.org/en/latest/topics/spiders.html)
- [Requests, responses, encoding and errbacks](https://docs.scrapy.org/en/latest/topics/request-response.html)
- [Selectors and offline HtmlResponse construction](https://docs.scrapy.org/en/latest/topics/selectors.html)
- [uv projects and GitHub Actions integration](https://docs.astral.sh/uv/guides/integration/github/)
- [Pytest temporary-path fixtures](https://docs.pytest.org/en/stable/how-to/tmp_path.html)
- [Ruff rule selection](https://docs.astral.sh/ruff/linter/)

The resolved lockfile contains Scrapy 2.20.0. This project requires the async-start API available from Scrapy 2.13 and constrains Scrapy below major version 3.
