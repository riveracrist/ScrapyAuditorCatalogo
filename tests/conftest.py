"""Explicitly synthetic fixtures. Network is forbidden throughout the test suite."""

import socket

import pytest

from catalog_auditor import PARSER_VERSION, SCHEMA_VERSION, SOURCE
from catalog_auditor.acquisition import Acquisition
from catalog_auditor.core import (
    append_jsonl,
    exclusive_bytes,
    file_hash,
    new_id,
    output_hashes,
    stage_path,
    timestamp,
    write_json,
)
from catalog_auditor.demo import fixture_bytes


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Tests must not contact the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


@pytest.fixture
def raw_record():
    from catalog_auditor.core import digest

    url = "https://books.toscrape.com/catalogue/synthetic/index.html"
    doc_id = digest(url.encode())
    return {
        "schema_version": SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "source": SOURCE,
        "parse_id": "parse_test",
        "run_id": "run_test",
        "document_id": doc_id,
        "document_path": f"documents/{doc_id}.html",
        "content_sha256": "a" * 64,
        "manifest_line": 1,
        "url": url,
        "acquired_at": "2026-01-01T12:00:00Z",
        "upc_raw": "a897fe39b1053632",
        "name_raw": "  A Synthetic Café Book  ",
        "category_raw": "Poetry",
        "description_raw": " A synthetic description. ",
        "price_raw": "£51.77",
        "price_excl_tax_raw": "£51.77",
        "tax_raw": "£0.00",
        "availability_raw": "In stock (22 available)",
        "rating_raw": "star-rating Three",
        "reviews_raw": "0",
        "image_url_raw": "../../media/synthetic-cover.jpg",
        "image_url": "https://books.toscrape.com/media/synthetic-cover.jpg",
    }


@pytest.fixture
def make_parse(tmp_path, raw_record):
    """Build raw unit inputs directly; parser integration uses real HtmlResponse separately."""

    def create(overrides=None, *, raw_tail=b"", source_status="complete"):
        overrides = [{}] if overrides is None else overrides
        data = tmp_path / "data"
        acquisition = Acquisition(data, synthetic=True)
        parse_id = new_id("parse")
        directory = stage_path(data, "parses", parse_id)
        directory.mkdir(parents=True)
        exclusive_bytes(directory / "raw.jsonl", b"")
        exclusive_bytes(directory / "errors.jsonl", b"")
        for index, changes in enumerate(overrides, 1):
            url = f"https://books.toscrape.com/catalogue/synthetic-{index}/index.html"
            acquisition.schedule(url, "product")
            manifest = acquisition.capture(
                requested_url=url,
                final_url=url,
                body=fixture_bytes(),
                encoding="utf-8",
                page_type="product",
                acquired_at=raw_record["acquired_at"],
            )
            acquisition.success(url, "product")
            row = {
                **raw_record,
                "run_id": acquisition.run_id,
                "parse_id": parse_id,
                "document_id": manifest["document_id"],
                "document_path": manifest["path"],
                "content_sha256": manifest["content_sha256"],
                "manifest_line": index,
                "url": url,
                **changes,
            }
            append_jsonl(directory / "raw.jsonl", row)
        run = acquisition.finish()
        if raw_tail:
            with (directory / "raw.jsonl").open("ab") as stream:
                stream.write(raw_tail)
        metadata = {
            "schema_version": SCHEMA_VERSION,
            "parser_version": PARSER_VERSION,
            "parse_id": parse_id,
            "run_id": run["run_id"],
            "source_status": run["status"],
            "scope": "catalog",
            "synthetic": True,
            "status": source_status,
            "started_at": timestamp(),
            "finished_at": timestamp(),
            "inputs": {
                "manifest_sha256": file_hash(acquisition.directory / "manifest.jsonl"),
                "run_sha256": file_hash(acquisition.directory / "run.json"),
            },
            "outputs": output_hashes(directory, ("raw.jsonl", "errors.jsonl")),
        }
        write_json(directory / "parse.json", metadata)
        return data, metadata

    return create
