import sqlite3
from datetime import UTC, datetime

import pytest

from catalog_auditor.audit import audit_parse
from catalog_auditor.core import ArtifactError, iter_jsonl, read_json, stage_path, write_json
from catalog_auditor.database import persist_audit
from catalog_auditor.report import generate_report

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def audit(data, parsed):
    return audit_parse(data, parsed["parse_id"], now=NOW)


def rows(path):
    return [r for _, r, error in iter_jsonl(path) if not error]


def test_ranking_exclusive_counts_and_issue_retention(make_parse):
    data, parsed = make_parse(
        [
            {"price_raw": "£0.00"},
            {"rating_raw": "unknown"},
            {},
            {},
            {"upc_raw": None},
            {"upc_raw": "1234567890abcdef", "rating_raw": "unknown"},
        ]
    )
    result = audit(data, parsed)
    directory = stage_path(data, "audits", result["audit_id"])
    records = rows(directory / "records.jsonl")
    assert [r["classification"] for r in records] == [
        "duplicate",
        "duplicate",
        "valid",
        "duplicate",
        "invalid",
        "warning",
    ]
    assert [r["representative_raw_line"] for r in records[:4]] == [3, 3, 3, 3]
    summary = read_json(directory / "summary.json")
    counts = summary["counts"]
    assert counts["raw_lines"] == 6
    assert sum(counts[k] for k in ("valid", "warning", "invalid", "duplicate")) == 6
    assert counts["accepted"] + counts["rejected"] == 6
    assert counts["accepted"] == 2
    assert summary["issue_codes"]["PRICE_INVALID"] == 1
    assert summary["issue_codes"]["DUPLICATE"] == 3
    assert summary["business"]["prices_by_currency"]["GBP"]["sum"] == "103.54"
    assert summary["completeness"]["upc"]["total"] == 6
    assert summary["completeness"]["upc"]["present"] == 5
    assert (
        result["status"] == "complete"
    )  # Expected business rejections are not operational failures.


def test_duplicate_references_invalid_representative(make_parse):
    data, parsed = make_parse([{"name_raw": None}, {"name_raw": None, "rating_raw": "bad"}])
    result = audit(data, parsed)
    records = rows(stage_path(data, "audits", result["audit_id"]) / "records.jsonl")
    assert [r["classification"] for r in records] == ["invalid", "duplicate"]
    assert records[1]["representative_raw_line"] == 1


def test_empty_denominators_and_partial_source(make_parse, tmp_path):
    data, parsed = make_parse([])
    result = audit(data, parsed)
    directory = stage_path(data, "audits", result["audit_id"])
    summary = read_json(directory / "summary.json")
    assert result["status"] == "partial"
    assert summary["acceptance_pct"] is None
    assert summary["business"]["mean_rating"] is None
    assert summary["business"]["total_stock"] is None
    assert summary["completeness"]["name"]["pct"] is None
    report = generate_report(data, tmp_path / "reports", result["audit_id"])
    assert "N/A" in __import__("pathlib").Path(report["path"]).read_text()


def test_bad_json_is_counted_and_partial(make_parse):
    data, parsed = make_parse(raw_tail=b'\n{"truncated":\n{"name_raw": NaN}\n')
    result = audit(data, parsed)
    assert result["counts"]["raw_lines"] == 4
    assert result["counts"]["operational_errors"] == 3
    assert result["status"] == "partial"


def test_audit_versions_preserved_and_input_hash_verified(make_parse):
    data, parsed = make_parse()
    first, second = audit(data, parsed), audit(data, parsed)
    assert first["audit_id"] != second["audit_id"]
    assert stage_path(data, "audits", first["audit_id"]).exists()
    raw = stage_path(data, "parses", parsed["parse_id"]) / "raw.jsonl"
    with raw.open("ab") as stream:
        stream.write(b"{}\n")
    with pytest.raises(ArtifactError, match="hash mismatch"):
        audit(data, parsed)


def test_warning_fields_excluded_from_indicators(make_parse):
    data, parsed = make_parse(
        [
            {
                "rating_raw": "unknown",
                "availability_raw": "In stock (0 available)",
                "reviews_raw": "-1",
            }
        ]
    )
    result = audit(data, parsed)
    summary = read_json(stage_path(data, "audits", result["audit_id"]) / "summary.json")
    assert result["counts"]["accepted"] == 1
    assert summary["business"]["mean_rating"] is None
    assert summary["business"]["total_stock"] is None
    assert summary["business"]["in_stock_pct"] is None
    assert summary["business"]["total_reviews"] is None


def test_sqlite_five_tables_pence_nullable_upc_and_idempotence(make_parse):
    data, parsed = make_parse([{}, {"upc_raw": None}])
    result = audit(data, parsed)
    assert persist_audit(data, result["audit_id"])["imported"]
    assert not persist_audit(data, result["audit_id"])["imported"]
    with sqlite3.connect(data / "catalog.sqlite3") as db:
        assert (
            db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] == 5
        )
        assert db.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 2
        assert db.execute("SELECT price_pence FROM products WHERE raw_line=1").fetchone()[0] == 5177
        assert db.execute("SELECT upc FROM products WHERE raw_line=2").fetchone()[0] is None
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    path = stage_path(data, "audits", result["audit_id"]) / "audit.json"
    changed = read_json(path)
    changed["config"]["max_age_days"] = 3
    write_json(path, changed, replace=True)
    with pytest.raises(ArtifactError, match="Conflicting content"):
        persist_audit(data, result["audit_id"])


def test_sqlite_rolls_back_failed_import(make_parse, monkeypatch):
    data, parsed = make_parse()
    result = audit(data, parsed)
    import catalog_auditor.database as database

    real_records = database.records

    def broken(path):
        if path.name == "issues.jsonl":
            raise ArtifactError("synthetic failure")
        yield from real_records(path)

    monkeypatch.setattr(database, "records", broken)
    with pytest.raises(ArtifactError):
        persist_audit(data, result["audit_id"])
    with sqlite3.connect(data / "catalog.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM audit_runs").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM acquisition_runs").fetchone()[0] == 0


def test_report_escapes_and_regenerates_without_rules(make_parse, tmp_path, monkeypatch):
    data, parsed = make_parse(
        [
            {"category_raw": '<script>alert("x")</script>'},
            {"name_raw": "<img src=x onerror=alert(1)>", "upc_raw": None},
        ]
    )
    result = audit(data, parsed)
    directory = stage_path(data, "audits", result["audit_id"])
    immutable = {p.name: p.read_bytes() for p in directory.iterdir()}

    def forbidden(*args, **kwargs):
        raise AssertionError("Report must not rerun rules")

    monkeypatch.setattr("catalog_auditor.audit.audit_record", forbidden)
    reports = tmp_path / "reports"
    generate_report(data, reports, result["audit_id"])
    path = reports / result["audit_id"] / "report.html"
    first = path.read_bytes()
    assert b"<script>" not in first
    assert b"&lt;script&gt;" in first
    assert b"<img src=x" not in first
    assert b'role="img"' in first
    generate_report(data, reports, result["audit_id"])
    assert first == path.read_bytes()
    assert immutable == {p.name: p.read_bytes() for p in directory.iterdir()}


def test_csv_formula_values_are_neutralized(make_parse):
    data, parsed = make_parse([{"name_raw": "=HYPERLINK(1)"}])
    result = audit(data, parsed)
    directory = stage_path(data, "audits", result["audit_id"])
    assert "'=HYPERLINK(1)" in (directory / "accepted.csv").read_text()
    assert rows(directory / "accepted.jsonl")[0]["name"] == "=HYPERLINK(1)"


def test_write_failure_leaves_failed_stage(make_parse, monkeypatch):
    data, parsed = make_parse()
    import catalog_auditor.audit as audit_module

    original = audit_module.append_jsonl

    def fail(path, value):
        if path.name == "accepted.jsonl":
            raise OSError("disk full")
        original(path, value)

    monkeypatch.setattr(audit_module, "append_jsonl", fail)
    with pytest.raises(OSError):
        audit(data, parsed)
    directories = list((data / "audits").iterdir())
    metadata = read_json(directories[0] / "audit.json")
    assert metadata["status"] == "failed"
    assert "outputs" not in metadata


def test_report_failure_keeps_failed_receipt(make_parse, tmp_path, monkeypatch):
    data, parsed = make_parse()
    result = audit(data, parsed)

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("catalog_auditor.report.atomic_bytes", fail)
    with pytest.raises(OSError):
        generate_report(data, tmp_path / "reports", result["audit_id"])
    receipt = read_json(tmp_path / "reports" / result["audit_id"] / "report.json")
    assert receipt["status"] == "failed"
