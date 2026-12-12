"""Offline extraction. This module never creates a request or crawler."""

import codecs
from urllib.parse import urljoin

from scrapy.http import HtmlResponse

from . import PARSER_VERSION, SCHEMA_VERSION, SOURCE
from .acquisition import source_url
from .core import (
    ArtifactError,
    append_jsonl,
    digest,
    exclusive_bytes,
    file_hash,
    iter_jsonl,
    new_id,
    output_hashes,
    read_json,
    safe_path,
    stage_path,
    timestamp,
    write_json,
)

DEFAULT_NAME_SELECTOR = ".product_main h1"


def node_text(nodes):
    if not nodes:
        return None
    return "".join(nodes[0].xpath(".//text()").getall())


def extract(response, *, name_selector=DEFAULT_NAME_SELECTOR):
    if not response.css("article.product_page"):
        raise ArtifactError("Missing product page structure")
    info = {}
    for row in response.css("table.table-striped tr"):
        key = node_text(row.css("th"))
        if key is not None:
            info[key.strip()] = node_text(row.css("td"))
    image = response.css(".carousel img::attr(src)").get()
    return {
        "name_raw": node_text(response.css(name_selector)),
        "upc_raw": info.get("UPC"),
        "category_raw": node_text(response.css(".breadcrumb li:nth-last-child(2) a")),
        "description_raw": node_text(response.css("#product_description + p")),
        "price_raw": info.get("Price (incl. tax)"),
        "price_excl_tax_raw": info.get("Price (excl. tax)"),
        "tax_raw": info.get("Tax"),
        "availability_raw": info.get("Availability"),
        "rating_raw": response.css(".product_main .star-rating::attr(class)").get(),
        "reviews_raw": info.get("Number of reviews"),
        "product_type_raw": info.get("Product Type"),
        "image_url_raw": image,
        "image_url": urljoin(response.url, image) if image else None,
    }


def verified_response(directory, row, run_id):
    if row["schema_version"] != SCHEMA_VERSION or row["source"] != SOURCE:
        raise ArtifactError("Unsupported manifest schema/source")
    if row["run_id"] != run_id:
        raise ArtifactError("Manifest run identity mismatch")
    source_url(row["final_url"])
    source_url(row["requested_url"])
    url_hash = digest(row["final_url"].encode("utf-8"))
    if row["url_sha256"] != url_hash or row["document_id"] != url_hash:
        raise ArtifactError("URL hash mismatch")
    if row["path"] != f"documents/{url_hash}.html":
        raise ArtifactError("Document path does not match identity")
    if row["http_status"] != 200 or "html" not in row["content_type"].lower():
        raise ArtifactError("Not a successful HTML document")
    if not isinstance(row["encoding"], str) or not row["encoding"]:
        raise ArtifactError("Missing recorded encoding")
    codecs.lookup(row["encoding"])
    body = safe_path(directory, row["path"]).read_bytes()
    if len(body) != row["size_bytes"] or digest(body) != row["content_sha256"]:
        raise ArtifactError("Document size/content hash mismatch")
    return HtmlResponse(url=row["final_url"], body=body, encoding=row["encoding"])


def validate_selector(name_selector):
    try:
        HtmlResponse(url="https://books.toscrape.com/", body=b"<html/>", encoding="utf-8").css(
            name_selector
        )
    except Exception as exc:
        raise ValueError(f"Invalid name selector: {name_selector}") from exc


def parse_run(data_dir, run_id, *, name_selector=DEFAULT_NAME_SELECTOR):
    # Fail fast for invalid selectors, before creating an artifact directory.
    validate_selector(name_selector)
    source = stage_path(data_dir, "runs", run_id)
    run = read_json(safe_path(source, "run.json"))
    if run["run_id"] != run_id or run["schema_version"] != SCHEMA_VERSION:
        raise ArtifactError("Invalid run metadata")
    manifest = safe_path(source, "manifest.jsonl")
    parse_id = new_id("parse")
    directory = stage_path(data_dir, "parses", parse_id)
    directory.mkdir(parents=True, exist_ok=False)
    metadata = {
        "schema_version": SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "parse_id": parse_id,
        "run_id": run_id,
        "source_status": run["status"],
        "scope": run["scope"],
        "synthetic": run["synthetic"],
        "started_at": timestamp(),
        "finished_at": None,
        "status": "running",
        "config": {"name_selector": name_selector},
        "inputs": {
            "manifest_sha256": file_hash(manifest),
            "run_sha256": file_hash(source / "run.json"),
        },
    }
    write_json(directory / "parse.json", metadata)
    counts = {"manifest_lines": 0, "non_products": 0, "processed": 0, "errors": 0}
    try:
        for name in ("raw.jsonl", "errors.jsonl"):
            exclusive_bytes(directory / name, b"")
        seen = set()
        expected = run.get("outputs", {}).get("manifest.jsonl")
        if expected and expected != metadata["inputs"]["manifest_sha256"]:
            raise ArtifactError("Manifest changed after acquisition closed")
        for line, row, error in iter_jsonl(manifest):
            counts["manifest_lines"] += 1
            try:
                if error:
                    raise ArtifactError(error)
                if row["page_type"] not in {"root", "category", "product"}:
                    raise ArtifactError("Unknown manifest page type")
                if row["page_type"] != "product":
                    counts["non_products"] += 1
                    continue
                response = verified_response(source, row, run_id)
                if row["document_id"] in seen:
                    raise ArtifactError("Repeated document in manifest")
                seen.add(row["document_id"])
                fields = extract(response, name_selector=name_selector)
                record = {
                    "schema_version": SCHEMA_VERSION,
                    "parser_version": PARSER_VERSION,
                    "parse_id": parse_id,
                    "run_id": run_id,
                    "source": SOURCE,
                    "document_id": row["document_id"],
                    "document_path": row["path"],
                    "content_sha256": row["content_sha256"],
                    "manifest_line": line,
                    "acquired_at": row["acquired_at"],
                    "url": row["final_url"],
                    **fields,
                }
            except (ValueError, KeyError, TypeError, OSError, LookupError) as exc:
                append_jsonl(
                    directory / "errors.jsonl",
                    {
                        "manifest_line": line,
                        "document_id": row.get("document_id") if row else None,
                        "code": "DOCUMENT_UNPROCESSABLE",
                        "message": str(exc),
                    },
                )
                counts["errors"] += 1
                continue
            append_jsonl(directory / "raw.jsonl", record)
            counts["processed"] += 1
        if file_hash(manifest) != metadata["inputs"]["manifest_sha256"]:
            raise ArtifactError("Manifest changed during parsing")
        metadata["status"] = (
            "complete"
            if counts["processed"] and not counts["errors"] and run["status"] == "complete"
            else "partial"
        )
        metadata["outputs"] = output_hashes(directory, ("raw.jsonl", "errors.jsonl"))
    except BaseException as exc:
        metadata.update(status="failed", error=str(exc))
        raise
    finally:
        metadata.update(finished_at=timestamp(), counts=counts)
        write_json(directory / "parse.json", metadata, replace=True)
    return metadata
