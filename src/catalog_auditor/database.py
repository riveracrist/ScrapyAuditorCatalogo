"""Optional SQLite delivery: five tables, foreign keys and atomic imports."""

import sqlite3
from decimal import Decimal

from .core import (
    ArtifactError,
    dumps,
    file_hash,
    iter_jsonl,
    read_json,
    safe_path,
    stage_path,
    verify_outputs,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS acquisition_runs (
    run_id TEXT PRIMARY KEY, metadata_sha256 TEXT NOT NULL, metadata_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    run_id TEXT NOT NULL REFERENCES acquisition_runs(run_id),
    document_id TEXT NOT NULL, content_sha256 TEXT NOT NULL, manifest_json TEXT NOT NULL,
    PRIMARY KEY (run_id, document_id)
);
CREATE TABLE IF NOT EXISTS audit_runs (
    audit_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES acquisition_runs(run_id),
    parse_id TEXT NOT NULL, content_sha256 TEXT NOT NULL, metadata_json TEXT NOT NULL,
    summary_json TEXT NOT NULL, parse_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    audit_id TEXT NOT NULL REFERENCES audit_runs(audit_id), raw_line INTEGER NOT NULL,
    upc TEXT,
    classification TEXT NOT NULL
        CHECK (classification IN ('valid','warning','invalid','duplicate')),
    price_pence INTEGER, currency TEXT, record_json TEXT NOT NULL,
    PRIMARY KEY (audit_id, raw_line)
);
CREATE TABLE IF NOT EXISTS issues (
    audit_id TEXT NOT NULL, issue_position INTEGER NOT NULL, raw_line INTEGER NOT NULL,
    code TEXT NOT NULL, severity TEXT NOT NULL,
    original_json TEXT NOT NULL, issue_json TEXT NOT NULL,
    PRIMARY KEY (audit_id, issue_position),
    FOREIGN KEY (audit_id, raw_line) REFERENCES products(audit_id, raw_line)
);
"""


def records(path):
    for line, row, error in iter_jsonl(path):
        if error:
            raise ArtifactError(f"Invalid artifact line {line}: {error}")
        yield line, row


def persist_audit(data_dir, audit_id, *, sqlite_path="catalog.sqlite3"):
    directory = stage_path(data_dir, "audits", audit_id)
    audit = read_json(safe_path(directory, "audit.json"))
    if audit["audit_id"] != audit_id or audit["status"] not in {"complete", "partial"}:
        raise ArtifactError("Audit is not finalized")
    verify_outputs(directory, audit)
    audit_hash = file_hash(directory / "audit.json")
    db = safe_path(data_dir, sqlite_path)
    db.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT content_sha256 FROM audit_runs WHERE audit_id=?", (audit_id,)
            ).fetchone()
            if existing:
                if existing[0] != audit_hash:
                    raise ArtifactError("Conflicting content for an already persisted audit")
                return {
                    "audit_id": audit_id,
                    "database": str(db),
                    "imported": False,
                    "status": audit["status"],
                }
            run_dir = stage_path(data_dir, "runs", audit["run_id"])
            parse_dir = stage_path(data_dir, "parses", audit["parse_id"])
            run_path, parse_path = (
                safe_path(run_dir, "run.json"),
                safe_path(parse_dir, "parse.json"),
            )
            run, parsed = read_json(run_path), read_json(parse_path)
            if file_hash(parse_path) != audit["inputs"]["parse_sha256"]:
                raise ArtifactError("Parse metadata changed after audit")
            if file_hash(run_path) != parsed["inputs"]["run_sha256"]:
                raise ArtifactError("Run metadata changed after parsing")
            manifest = safe_path(run_dir, "manifest.jsonl")
            if file_hash(manifest) != parsed["inputs"]["manifest_sha256"]:
                raise ArtifactError("Manifest changed after parsing")
            run_hash = file_hash(run_path)
            previous = connection.execute(
                "SELECT metadata_sha256 FROM acquisition_runs WHERE run_id=?", (audit["run_id"],)
            ).fetchone()
            if previous and previous[0] != run_hash:
                raise ArtifactError("Conflicting acquisition metadata")
            if not previous:
                connection.execute(
                    "INSERT INTO acquisition_runs VALUES (?,?,?)",
                    (
                        audit["run_id"],
                        run_hash,
                        dumps(run),
                    ),
                )
                for _, doc in records(manifest):
                    connection.execute(
                        "INSERT INTO documents VALUES (?,?,?,?)",
                        (
                            audit["run_id"],
                            doc["document_id"],
                            doc["content_sha256"],
                            dumps(doc),
                        ),
                    )
            connection.execute(
                "INSERT INTO audit_runs VALUES (?,?,?,?,?,?,?)",
                (
                    audit_id,
                    audit["run_id"],
                    audit["parse_id"],
                    audit_hash,
                    dumps(audit),
                    dumps(read_json(directory / "summary.json")),
                    dumps(parsed),
                ),
            )
            for _, record in records(directory / "records.jsonl"):
                price = record["price"]
                pence = int(Decimal(price) * 100) if price is not None else None
                connection.execute(
                    "INSERT INTO products VALUES (?,?,?,?,?,?,?)",
                    (
                        audit_id,
                        record["raw_line"],
                        record["upc"],
                        record["classification"],
                        pence,
                        record["currency"],
                        dumps(record),
                    ),
                )
            for position, issue in records(directory / "issues.jsonl"):
                connection.execute(
                    "INSERT INTO issues VALUES (?,?,?,?,?,?,?)",
                    (
                        audit_id,
                        position,
                        issue["raw_line"],
                        issue["code"],
                        issue["severity"],
                        dumps(issue["original"]),
                        dumps(issue),
                    ),
                )
        return {
            "audit_id": audit_id,
            "database": str(db),
            "imported": True,
            "status": audit["status"],
        }
    finally:
        connection.close()
