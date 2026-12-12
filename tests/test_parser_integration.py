"""Full HTML pipeline tests. Require the project's Scrapy dependency; never use HTTP."""

from pathlib import Path

import pytest

pytest.importorskip("scrapy", reason="Scrapy must be installed to run HTML integration tests")

from scrapy.http import HtmlResponse  # noqa: E402

from catalog_auditor.acquisition import Acquisition  # noqa: E402
from catalog_auditor.core import file_hash, iter_jsonl, read_json, stage_path  # noqa: E402
from catalog_auditor.demo import fixture_bytes, run_demo, seed_demo  # noqa: E402
from catalog_auditor.parser import extract, parse_run  # noqa: E402


def test_invalid_selector_is_argument_error(tmp_path):
    from catalog_auditor.cli import main

    with pytest.raises(SystemExit) as exc:
        main(
            ["parse", "--run-id", "missing", "--data-dir", str(tmp_path), "--name-selector", "h1["]
        )
    assert exc.value.code == 2
    assert not (tmp_path / "parses").exists()


def test_extract_original_text_encoding_and_relative_url():
    response = HtmlResponse(
        url="https://books.toscrape.com/catalogue/synthetic/index.html",
        body=fixture_bytes(),
        encoding="utf-8",
    )
    raw = extract(response)
    assert raw["name_raw"] == "  A Synthetic Café Book  "
    assert raw["price_raw"] == "£51.77"
    assert raw["reviews_raw"] == "0"
    assert raw["rating_raw"] == "star-rating Three"
    assert raw["category_raw"] == "Poetry"
    assert raw["description_raw"] == "A deliberately synthetic description with inline text."
    assert raw["image_url"] == "https://books.toscrape.com/media/synthetic-cover.jpg"
    assert raw["image_url_raw"] == "../../media/synthetic-cover.jpg"


def test_missing_fields_are_null_and_no_commercial_conversion():
    response = HtmlResponse(
        url="https://books.toscrape.com/catalogue/synthetic/index.html",
        body=(
            b'<article class="product_page"><div class="product_main"><h1>Test</h1></div></article>'
        ),
        encoding="utf-8",
    )
    raw = extract(response)
    assert raw["name_raw"] == "Test"
    assert raw["price_raw"] is None
    assert raw["upc_raw"] is None
    assert raw["availability_raw"] is None


def test_image_resolution_uses_final_url_even_with_html_base():
    body = fixture_bytes().replace(b"<head>", b'<head><base href="https://unrelated.invalid/">')
    response = HtmlResponse(
        url="https://books.toscrape.com/catalogue/synthetic/index.html",
        body=body,
        encoding="utf-8",
    )
    assert extract(response)["image_url"] == "https://books.toscrape.com/media/synthetic-cover.jpg"


def test_corrupt_document_reconciles_without_mutating_source(tmp_path):
    run = seed_demo(tmp_path)
    directory = stage_path(tmp_path, "runs", run["run_id"])
    document = next((directory / "documents").iterdir())
    document.write_bytes(b"corrupt")
    before = {p.name: file_hash(p) for p in (directory / "documents").iterdir()}
    result = parse_run(tmp_path, run["run_id"])
    assert result["counts"] == {"manifest_lines": 5, "processed": 4, "errors": 1, "non_products": 0}
    assert result["status"] == "partial"
    assert before == {p.name: file_hash(p) for p in (directory / "documents").iterdir()}


def test_recorded_encoding_and_final_url_are_used(tmp_path):
    acquisition = Acquisition(tmp_path, synthetic=True)
    requested = "https://books.toscrape.com/catalogue/old/index.html"
    final = "https://books.toscrape.com/catalogue/new/index.html"
    acquisition.schedule(requested, "product")
    body = (
        fixture_bytes()
        .decode()
        .replace('charset="utf-8"', 'charset="windows-1252"')
        .encode("cp1252")
    )
    acquisition.capture(
        requested_url=requested, final_url=final, body=body, encoding="cp1252", page_type="product"
    )
    acquisition.success(requested, "product")
    run = acquisition.finish()
    parsed = parse_run(tmp_path, run["run_id"])
    raw = list(iter_jsonl(stage_path(tmp_path, "parses", parsed["parse_id"]) / "raw.jsonl"))[0][1]
    assert raw["price_raw"] == "£51.77"
    assert raw["url"] == final
    assert "Café" in raw["name_raw"]


def test_demo_full_pipeline_and_selector_change_without_http(tmp_path):
    data, reports = tmp_path / "data", tmp_path / "reports"
    result = run_demo(data, reports)
    assert result["accepted_before_selector_change"] == 2
    assert result["accepted_after_selector_change"] == 3
    assert result["document_hashes_unchanged"]
    assert result["sqlite_reimport_was_noop"]
    assert len(set(result["parse_ids"])) == 2
    assert len(set(result["audit_ids"])) == 2
    assert all(Path(p).is_file() for p in result["reports"])
    for audit_id in result["audit_ids"]:
        summary = read_json(stage_path(data, "audits", audit_id) / "summary.json")
        assert summary["counts"]["raw_lines"] == 5


def test_parser_write_failure_is_not_complete(tmp_path, monkeypatch):
    run = seed_demo(tmp_path)

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("catalog_auditor.parser.append_jsonl", fail)
    with pytest.raises(OSError):
        parse_run(tmp_path, run["run_id"])
    directory = next((tmp_path / "parses").iterdir())
    assert read_json(directory / "parse.json")["status"] == "failed"
