"""Deterministic synthetic input shapes, with fresh run identities and timestamps."""

from importlib.resources import files

from .acquisition import Acquisition
from .audit import audit_parse
from .core import file_hash, safe_path, stage_path
from .database import persist_audit
from .report import generate_report


def fixture_bytes():
    return files("catalog_auditor").joinpath("fixtures/product.html").read_bytes()


def seed_demo(data_dir):
    acquisition = Acquisition(data_dir, synthetic=True)
    base = fixture_bytes()
    variants = [
        ("good", base),
        ("duplicate", base.replace(b"Three", b"Unknown")),
        (
            "invalid",
            base.replace(b"a897fe39b1053632", b"invalid-upc").replace(
                "£51.77".encode(), "£0.00".encode()
            ),
        ),
        (
            "warning",
            base.replace(b"a897fe39b1053632", b"1234567890abcdef").replace(b"Three", b"Unknown"),
        ),
        (
            "selector-change",
            base.replace(b"a897fe39b1053632", b"fedcba0987654321")
            .replace(b"<h1>", b'<h2 class="book-title">')
            .replace(b"</h1>", b"</h2>"),
        ),
    ]
    for slug, body in variants:
        url = f"https://books.toscrape.com/catalogue/synthetic-{slug}/index.html"
        acquisition.schedule(url, "product")
        acquisition.capture(
            requested_url=url, final_url=url, body=body, encoding="utf-8", page_type="product"
        )
        acquisition.success(url, "product")
    return acquisition.finish()


def run_demo(data_dir, reports_dir, *, sqlite_path="catalog.sqlite3"):
    # Import only when offline parsing is requested; the core CLI needs no Scrapy import.
    from .parser import parse_run

    run = seed_demo(data_dir)
    directory = stage_path(data_dir, "runs", run["run_id"])
    before = {p.name: file_hash(p) for p in safe_path(directory, "documents").iterdir()}
    first_parse = parse_run(data_dir, run["run_id"])
    first_audit = audit_parse(data_dir, first_parse["parse_id"])
    second_parse = parse_run(
        data_dir, run["run_id"], name_selector=".product_main h1, .product_main h2.book-title"
    )
    second_audit = audit_parse(data_dir, second_parse["parse_id"])
    after = {p.name: file_hash(p) for p in safe_path(directory, "documents").iterdir()}
    if before != after:
        raise RuntimeError("Acquisition documents changed")
    persist_audit(data_dir, first_audit["audit_id"], sqlite_path=sqlite_path)
    persist_audit(data_dir, second_audit["audit_id"], sqlite_path=sqlite_path)
    idempotent = persist_audit(data_dir, second_audit["audit_id"], sqlite_path=sqlite_path)
    reports = [
        generate_report(data_dir, reports_dir, a["audit_id"]) for a in (first_audit, second_audit)
    ]
    return {
        "status": "complete",
        "synthetic": True,
        "run_id": run["run_id"],
        "parse_ids": [first_parse["parse_id"], second_parse["parse_id"]],
        "audit_ids": [first_audit["audit_id"], second_audit["audit_id"]],
        "accepted_before_selector_change": first_audit["counts"]["accepted"],
        "accepted_after_selector_change": second_audit["counts"]["accepted"],
        "document_hashes_unchanged": before == after,
        "sqlite_reimport_was_noop": not idempotent["imported"],
        "reports": [r["path"] for r in reports],
    }
