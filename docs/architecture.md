# Architecture

## Stage boundaries

```mermaid
flowchart LR
    Site[Books to Scrape] --> Spider[Navigation-only Scrapy spider]
    Spider --> HTML[Immutable callback body files]
    Spider --> Manifest[Confirmed-write manifest]
    Spider --> Journal[Discovery and scheduling journal]
    HTML --> Parser[Offline parser]
    Manifest --> Parser
    Parser --> Raw[Versioned raw JSONL]
    Parser --> ParseErrors[Structural and integrity errors]
    Raw --> Rules[Normalization and quality rules]
    Rules --> Spool[Temporary SQLite spool]
    Spool --> Results[Classified records and all issues]
    Results --> Exports[Accepted JSONL/CSV and rejected JSONL]
    Results --> Summary[Durable summary and audit configuration]
    Results --> Database[Optional five-table SQLite delivery]
    Summary --> Report[Self-contained HTML and Markdown]
    Journal --> Recovery[New linked acquisition]
    Recovery --> Spider
```

`acquisition.py` does filesystem bookkeeping and scheduling limits. `spider.py` is the only module that instantiates requests or a crawler. `parser.py` receives a saved acquisition ID and never starts a reactor or HTTP client. `normalize.py` is a pure function of one raw record, the evaluation clock and configured age limit. `audit.py` owns streaming, duplicate selection and durable outputs. `database.py` and `report.py` consume finalized artifacts.

The CLI imports Scrapy lazily: inspecting an acquisition, auditing pre-existing raw records, persisting results and regenerating reports do not require a running crawler. A fresh CLI process is used for each crawl because the underlying reactor is a process-level resource.

## Identities and lineage

```mermaid
erDiagram
    ACQUISITION_RUN ||--o{ DOCUMENT : saves
    ACQUISITION_RUN ||--o{ PARSE : reparsed_as
    PARSE ||--o{ RAW_RECORD : emits
    PARSE ||--o{ AUDIT : evaluated_as
    AUDIT ||--o{ CLASSIFIED_RECORD : contains
    CLASSIFIED_RECORD ||--o{ ISSUE : has
    AUDIT ||--o{ REPORT : renders
```

This is the logical artifact model; `PARSE` is represented by immutable files and embedded metadata in the five-table delivery database. Each stage ID combines a UTC timestamp and random suffix. A document ID is SHA-256 of its final URL; a content hash independently identifies the saved body. Normalized products are keyed by `(audit_id, raw_line)`, independently of business identifiers.

Parsing and auditing always create a new directory. Their metadata records schema/parser/rules versions, effective configuration, evaluation clock, input hashes, outputs, status and timings. Reports belong to an audit and can be regenerated. Changing a selector changes parse configuration; changing rule behavior requires incrementing `RULES_VERSION`.

## Deduplication without retaining all records in memory

1. Read one physical raw line at a time, preserving malformed-line positions.
2. Normalize and validate it; spool its normalized record, issues and ranking fields into a temporary SQLite database.
3. Scan the spool in raw order. For valid UPCs, select the lowest `(critical_count, warning_count, raw_line)` within the same source/UPC group.
4. Give non-representatives `duplicate` classification while retaining their other issues. Classify representatives as invalid, warning or valid.
5. Stream exports and issue lines while accumulating counts and sums. Only grouped aggregates live in memory.
6. Flush outputs, hash them, finalize metadata and remove the spool. A crash can leave a spool in a `running` directory; it is never an accepted result.

## Interrupted acquisition

```mermaid
sequenceDiagram
    participant S as Spider
    participant J as Journal
    participant F as HTML file
    participant M as Manifest
    S->>J: discovered URL
    S->>J: scheduled unique URL
    S->>F: exclusive write, flush, fsync
    S->>M: append confirmed receipt, flush, fsync
    S->>J: completed after structural checks
    Note over F,M: Crash here can leave an orphan file
    Note over M,J: Crash here conservatively leaves a pending URL
```

A failed write cannot create a successful receipt in the manifest. Inspection recognizes files with no receipt. Recovery re-fetches known pending URLs into a new run; it never repairs the original acquisition in place. The parent and child remain independent evidence with separate scope and status.

## Filesystem model

Configured roots are resolved and checked for symlinks. IDs accept only a restricted ASCII alphabet. Artifact references must be portable relative paths without traversal, Windows drive prefixes or symlink components. Reads verify recorded hashes, while document writes use exclusive creation. Metadata and derived reports use temporary files and atomic replacement.

This is a local single-owner workspace contract, not a defense against another process concurrently replacing directory components during a filesystem operation. Each run/parser/audit has its own directory; do not mutate an acquisition while parsing it. File `fsync` protects confirmed writes within the platform's guarantees; filesystem snapshots/backups are still needed for hardware-loss recovery.
