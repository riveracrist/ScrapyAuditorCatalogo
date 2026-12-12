# Artifact contract, schema version 1

All JSON and JSONL files use UTF-8. JSON rejects NaN and infinity. JSONL line numbers are physical, one-based positions, including malformed or blank lines. Every processed stage has an ID and metadata file; incomplete stages are never silently accepted.

```text
data/
  runs/RUN_ID/
    run.json
    journal.jsonl
    manifest.jsonl
    errors.jsonl
    documents/FINAL_URL_SHA256.html
  parses/PARSE_ID/
    parse.json
    raw.jsonl
    errors.jsonl
  audits/AUDIT_ID/
    audit.json
    records.jsonl
    accepted.jsonl
    accepted.csv
    rejected.jsonl
    issues.jsonl
    errors.jsonl
    summary.json
  catalog.sqlite3              # optional
reports/AUDIT_ID/
  report.html
  report.es.html
  report.md
  report.es.md
  report.json                 # generation receipt and hashes
```

## Acquisition

`run.json` includes `schema_version`, `app_version`, `run_id`, `source`, `parent_run_id`, `scope`, `synthetic`, `config`, `started_at`, `finished_at`, `status`, close reason, counters, selected Scrapy statistics and hashes of finalized manifest/journal/error files. `scope` is `catalog` or `recovery`; synthetic provenance is explicit and independent of scope.

Each confirmed manifest entry has:

| Field | Meaning |
| --- | --- |
| `schema_version`, `run_id`, `source` | Acquisition identity and schema |
| `document_id`, `url_sha256` | SHA-256 of the final URL, UTF-8 encoded |
| `requested_url`, `final_url` | Scheduled origin and callback location |
| `content_sha256`, `size_bytes` | Exact saved body hash and byte count |
| `path` | `documents/FINAL_URL_SHA256.html`, relative to the run directory |
| `page_type` | `root`, `category` or `product` |
| `encoding`, `content_type`, `http_status` | Recorded callback decoding/response metadata |
| `retry_count`, `acquired_at` | Retry metadata and UTC acquisition time |

Same-final-URL callbacks with identical content and type reuse one receipt; conflicting content fails instead of overwriting. Completion journal entries refer to the confirmed document ID, including redirect aliases.

Journal events have `at`, `event`, `url`, `page_type`, and optional parent URL, document ID or error code. Event types are discovered, scheduled, completed and failed. The durable journal provides recovery candidates after a crash. Crawler errors use `REQUEST_FAILED`, `REQUEST_DROPPED` and `CALLBACK_FAILED`.

| Final acquisition state | Condition |
| --- | --- |
| `complete` | Navigation finished, at least one document saved, no failures/pending requests, uncapped catalog scope |
| `limited` | Clean cap-limited traversal or recovery; no unresolved scheduled failures |
| `interrupted` | Shutdown, cancellation or interrupt |
| `failed` | Failed close reason, errors, pending scheduled requests or no saved documents |

`running` is the initial state. A hard termination can leave it in place. Configuring a cap and reaching it conservatively marks a run limited even if the last observed link happened to match the cap exactly.

## Parsing

`parse.json` records IDs, schema/parser versions, effective selector configuration, acquisition status/scope, input manifest/run hashes, output hashes and counters. Every manifest line is reconciled as:

```text
manifest_lines = non_products + processed + errors
```

Only product entries produce raw records. Non-product entries are counted separately. Product bodies are verified before reconstruction/extraction. Unreadable, corrupt, wrong-type or structurally unusable documents produce `DOCUMENT_UNPROCESSABLE` with their manifest line and available document ID. A changed finalized manifest is an operational failure, not a selector failure.

Raw fields are `name_raw`, `upc_raw`, `category_raw`, `description_raw`, `price_raw`, `price_excl_tax_raw`, `tax_raw`, `availability_raw`, `rating_raw`, `reviews_raw`, `product_type_raw`, `image_url_raw`, and resolved `image_url`. They contain original text/attributes or null. Commercial numbers and categories are not normalized here.

Every raw record also carries `schema_version`, `parser_version`, `parse_id`, `run_id`, `source`, `document_id`, `document_path`, `content_sha256`, `manifest_line`, `acquired_at` and final `url`.

## Auditing

`audit.json` records `audit_id`, `parse_id`, `run_id`, schema/rules versions, source/acquisition statuses, scope, synthetic provenance, effective age limit and evaluation clock, input hashes, output hashes, status, times and counts.

`records.jsonl` includes every raw line with normalized fields, lineage, `classification`, and `representative_raw_line`. Accepted and rejected files are exclusive subsets. `issues.jsonl` contains one issue per line, including audit/parse ID, raw line, stable code, severity, field and original value. Duplicate issues additionally name the representative. Other original fields remain accessible through the immutable raw reference. Raw syntax errors also appear in `errors.jsonl` as `RAW_JSON_INVALID`.

Normalized prices are decimal strings with two fractional digits. Invalid conversions produce null, never an invented zero. Zero is retained where valid, including reviews and stock. UPCs are lowercased after validation; proper-name capitalization is unchanged. Timestamps are normalized to UTC.

```text
raw_lines = valid + warning + invalid + duplicate
accepted = valid + warning
rejected = invalid + duplicate
raw_lines = accepted + rejected
```

`summary.json` stores classification/issue counts, acceptance percentage, field-presence completeness and eligible commercial metrics. Price groups have currency, eligible count, sum, minimum, maximum and mean (rounded half-up to two decimals). Rating/stock/review/availability metrics include eligible counts. Percentages with zero denominator are null. `stock` presence means a stock-count segment was supplied in the raw availability text; it does not mean the count passed validation.

Parses and audits finalize as `complete` only when their source is complete, at least one product/raw record exists and no operational errors remain. Useful but incomplete results are `partial`; exceptions finalize as `failed` when the metadata write is possible. Expected business rejections do not make a complete audit operationally fail.

## SQLite

Five tables store acquisition metadata, manifests, audit metadata/summary/parse metadata, normalized products, and issues. Foreign keys connect documents/audits to acquisitions and issues to `(audit_id, raw_line)`. Every classified record is retained, including duplicates and products without UPC. `price_pence` is a signed 64-bit integer; normalization rejects amounts that cannot fit. Missing/invalid prices are SQL NULL.

Imports verify artifact hashes before an atomic transaction. The audit metadata hash covers its recorded output hashes. A repeated import of the same audit is a no-op; an ID/content conflict is rejected. There is no overwrite/upsert that silently revises an audit. SQLite delivery does not replace the HTML/raw artifact archive.

## Reports

Reports are derived only from finalized, hash-verified audits. Their generation receipt records the source audit hash and completion status; a failed regeneration is marked failed even if an older report file remains on disk. Each report file is replaced atomically, and the receipt is finalized last. Regeneration is a new rendering of the same decisions, not a new audit.

The English and Spanish HTML reports link to each other. The category table uses in-page search and pagination, so all categories are available in one table without duplicated rows. Book price extremes and per-category minimum, maximum and mean are calculated from the verified `accepted.jsonl`, separately by currency. The Markdown files are concise summaries; the HTML files contain the full indicators.
