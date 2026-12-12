"""Streaming normalization, deterministic deduplication and durable audit results."""

import csv
import os
import sqlite3
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

from . import RULES_VERSION, SCHEMA_VERSION
from .core import (
    ArtifactError,
    append_jsonl,
    dumps,
    exclusive_bytes,
    file_hash,
    iter_jsonl,
    loads,
    new_id,
    output_hashes,
    read_json,
    safe_path,
    stage_path,
    timestamp,
    utcnow,
    verify_outputs,
    write_json,
)
from .normalize import FIELDS, RAW_FIELDS, audit_record, text

EXPORT_FIELDS = (
    "audit_id",
    "raw_line",
    "classification",
    "representative_raw_line",
    "source",
    *FIELDS,
    "run_id",
    "parse_id",
    "document_id",
    "document_path",
    "manifest_line",
    "content_sha256",
)


def percentage(numerator, denominator):
    if denominator == 0:
        return None
    return float((Decimal(numerator) * 100 / Decimal(denominator)).quantize(Decimal("0.01")))


def csv_value(value):
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def audit_parse(data_dir, parse_id, *, max_age_days=None, now=None):
    if max_age_days is not None and (type(max_age_days) is not int or max_age_days < 0):
        raise ArtifactError("max_age_days must be a nonnegative integer")
    now = now or utcnow()
    source = stage_path(data_dir, "parses", parse_id)
    parsed = read_json(safe_path(source, "parse.json"))
    if parsed["parse_id"] != parse_id or parsed["schema_version"] != SCHEMA_VERSION:
        raise ArtifactError("Invalid parse metadata")
    if parsed["status"] not in {"complete", "partial"}:
        raise ArtifactError("Parsing did not produce a finalized result")
    verify_outputs(source, parsed)
    raw_path = safe_path(source, "raw.jsonl")
    audit_id = new_id("audit")
    directory = stage_path(data_dir, "audits", audit_id)
    directory.mkdir(parents=True, exist_ok=False)
    metadata = {
        "schema_version": SCHEMA_VERSION,
        "rules_version": RULES_VERSION,
        "audit_id": audit_id,
        "parse_id": parse_id,
        "run_id": parsed["run_id"],
        "source_status": parsed["status"],
        "acquisition_status": parsed["source_status"],
        "scope": parsed["scope"],
        "synthetic": parsed["synthetic"],
        "config": {"max_age_days": max_age_days, "evaluated_at": now.isoformat()},
        "inputs": {
            "raw_sha256": file_hash(raw_path),
            "parse_sha256": file_hash(source / "parse.json"),
        },
        "started_at": timestamp(),
        "finished_at": None,
        "status": "running",
    }
    write_json(directory / "audit.json", metadata)
    spool_path = directory / ".spool.sqlite3"
    counts = Counter(
        {
            k: 0
            for k in (
                "raw_lines",
                "valid",
                "warning",
                "invalid",
                "duplicate",
                "accepted",
                "rejected",
                "operational_errors",
                "critical_issues",
                "warning_issues",
            )
        }
    )
    completeness, issue_codes, categories = Counter(), Counter(), Counter()
    prices, ratings, stocks, availability, reviews = {}, Counter(), Counter(), Counter(), Counter()
    connection = None
    try:
        for name in (
            "records.jsonl",
            "accepted.jsonl",
            "rejected.jsonl",
            "issues.jsonl",
            "errors.jsonl",
        ):
            exclusive_bytes(directory / name, b"")
        connection = sqlite3.connect(spool_path)
        connection.execute("""CREATE TABLE spool (
            raw_line INTEGER PRIMARY KEY, source TEXT, upc TEXT,
            critical INTEGER, warnings INTEGER, record TEXT, issues TEXT)""")
        connection.execute(
            "CREATE INDEX identity_rank ON spool(source, upc, critical, warnings, raw_line)"
        )
        for line, raw, error in iter_jsonl(raw_path):
            counts["raw_lines"] += 1
            if error:
                raw = {}
                counts["operational_errors"] += 1
                append_jsonl(
                    directory / "errors.jsonl",
                    {
                        "raw_line": line,
                        "code": "RAW_JSON_INVALID",
                        "message": error,
                    },
                )
            record, issues = audit_record(
                raw,
                raw_line=line,
                parse_id=parse_id,
                run_id=parsed["run_id"],
                now=now,
                max_age_days=max_age_days,
            )
            if error:
                issues.append(
                    {
                        "code": "RAW_JSON_INVALID",
                        "field": "record",
                        "severity": "critical",
                        "original": None,
                    }
                )
            for field in FIELDS:
                # Presence measures completeness, independently of business validity.
                present = text(raw.get(RAW_FIELDS[field])) is not None
                if field == "stock":
                    present = " available)" in (text(raw.get("availability_raw")) or "")
                completeness[field] += present
            critical = sum(i["severity"] == "critical" for i in issues)
            warnings = sum(i["severity"] == "warning" for i in issues)
            connection.execute(
                "INSERT INTO spool VALUES (?,?,?,?,?,?,?)",
                (
                    line,
                    record["source"] if isinstance(record["source"], str) else None,
                    record["upc"],
                    critical,
                    warnings,
                    dumps(record),
                    dumps(issues),
                ),
            )
        connection.commit()
        with (directory / "accepted.csv").open("x", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=EXPORT_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for (
                line,
                src,
                upc,
                critical,
                warnings,
                packed_record,
                packed_issues,
            ) in connection.execute("SELECT * FROM spool ORDER BY raw_line"):
                record, issues = loads(packed_record), loads(packed_issues)
                representative = line
                if upc is not None:
                    representative = connection.execute(
                        """SELECT raw_line FROM spool
                        WHERE source IS ? AND upc = ? ORDER BY critical, warnings, raw_line LIMIT 1
                    """,
                        (src, upc),
                    ).fetchone()[0]
                if representative != line:
                    classification = "duplicate"
                    issues.append(
                        {
                            "code": "DUPLICATE",
                            "field": "upc",
                            "severity": "warning",
                            "original": upc,
                            "representative_raw_line": representative,
                        }
                    )
                else:
                    classification = "invalid" if critical else "warning" if warnings else "valid"
                record.update(
                    audit_id=audit_id,
                    classification=classification,
                    representative_raw_line=representative,
                )
                counts[classification] += 1
                append_jsonl(directory / "records.jsonl", record)
                for issue in issues:
                    counts[f"{issue['severity']}_issues"] += 1
                    issue_codes[issue["code"]] += 1
                    append_jsonl(
                        directory / "issues.jsonl",
                        {
                            "audit_id": audit_id,
                            "parse_id": parse_id,
                            "raw_line": line,
                            **issue,
                        },
                    )
                accepted = classification in {"valid", "warning"}
                counts["accepted" if accepted else "rejected"] += 1
                append_jsonl(
                    directory / ("accepted.jsonl" if accepted else "rejected.jsonl"), record
                )
                if not accepted:
                    continue
                writer.writerow({k: csv_value(v) for k, v in record.items()})
                categories[record["category"]] += 1
                group = prices.setdefault(
                    record["currency"],
                    {
                        "count": 0,
                        "sum": Decimal(0),
                        "min": None,
                        "max": None,
                    },
                )
                price = Decimal(record["price"])
                group["count"] += 1
                group["sum"] += price
                group["min"] = price if group["min"] is None else min(price, group["min"])
                group["max"] = price if group["max"] is None else max(price, group["max"])
                if record["rating"] is not None:
                    ratings[record["rating"]] += 1
                if record["stock"] is not None:
                    stocks["count"] += 1
                    stocks["sum"] += record["stock"]
                if record["availability"] is not None:
                    availability["in_stock" if record["availability"] else "out_of_stock"] += 1
                if record["reviews"] is not None:
                    reviews["count"] += 1
                    reviews["sum"] += record["reviews"]
            csv_file.flush()
            os.fsync(csv_file.fileno())
        if file_hash(raw_path) != metadata["inputs"]["raw_sha256"]:
            raise ArtifactError("Raw input changed during auditing")
        for group in prices.values():
            group["mean"] = (group["sum"] / group["count"]).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            for key in ("sum", "min", "max", "mean"):
                group[key] = f"{group[key]:.2f}"
        rated_count = sum(ratings.values())
        summary = {
            "audit_id": audit_id,
            "counts": dict(counts),
            "issue_codes": dict(issue_codes),
            "acceptance_pct": percentage(counts["accepted"], counts["raw_lines"]),
            "completeness": {
                f: {
                    "present": completeness[f],
                    "total": counts["raw_lines"],
                    "pct": percentage(completeness[f], counts["raw_lines"]),
                }
                for f in FIELDS
            },
            "business": {
                "population": "accepted records with valid values for each indicator",
                "categories": dict(categories),
                "prices_by_currency": prices,
                "ratings": dict(ratings),
                "rated_count": rated_count,
                "mean_rating": (
                    float(Decimal(sum(k * v for k, v in ratings.items())) / rated_count)
                    if rated_count
                    else None
                ),
                "stock_count": stocks["count"],
                "total_stock": stocks["sum"] if stocks["count"] else None,
                "availability": dict(availability),
                "in_stock_pct": percentage(availability["in_stock"], sum(availability.values())),
                "reviews_count": reviews["count"],
                "total_reviews": reviews["sum"] if reviews["count"] else None,
            },
        }
        write_json(directory / "summary.json", summary)
        metadata["status"] = (
            "complete"
            if counts["raw_lines"]
            and not counts["operational_errors"]
            and parsed["status"] == "complete"
            else "partial"
        )
        metadata["outputs"] = output_hashes(
            directory,
            (
                "records.jsonl",
                "accepted.jsonl",
                "accepted.csv",
                "rejected.jsonl",
                "issues.jsonl",
                "errors.jsonl",
                "summary.json",
            ),
        )
    except BaseException as exc:
        metadata.update(status="failed", error=str(exc))
        raise
    finally:
        if connection is not None:
            connection.close()
        spool_path.unlink(missing_ok=True)
        metadata.update(finished_at=timestamp(), counts=dict(counts))
        write_json(directory / "audit.json", metadata, replace=True)
    return metadata
