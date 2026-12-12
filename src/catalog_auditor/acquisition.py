"""Append-only acquisition storage. No HTML or business field extraction here."""

from urllib.parse import urldefrag, urlsplit

from . import SCHEMA_VERSION, SOURCE, __version__
from .core import (
    ArtifactError,
    append_jsonl,
    digest,
    exclusive_bytes,
    file_hash,
    iter_jsonl,
    new_id,
    read_json,
    safe_path,
    stage_path,
    timestamp,
    write_json,
)

SETTINGS = {
    "CONCURRENT_REQUESTS": 2,
    "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
    "DOWNLOAD_DELAY": 1.0,
    "RANDOMIZE_DOWNLOAD_DELAY": True,
    "AUTOTHROTTLE_ENABLED": True,
    "AUTOTHROTTLE_START_DELAY": 1.0,
    "AUTOTHROTTLE_TARGET_CONCURRENCY": 1.0,
    "DOWNLOAD_TIMEOUT": 30,
    "RETRY_TIMES": 2,
    "ROBOTSTXT_OBEY": True,
    "COOKIES_ENABLED": False,
    "TELNETCONSOLE_ENABLED": False,
    "USER_AGENT": "CatalogAuditor/0.1 (+offline research; Books to Scrape demo)",
    "LOG_LEVEL": "INFO",
}


def source_url(url):
    if not isinstance(url, str):
        raise ArtifactError("URL must be text")
    url = urldefrag(url)[0]
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"https", "http"}
        or parsed.netloc != SOURCE
        or parsed.username
        or parsed.query
        or not parsed.path.startswith("/")
    ):
        raise ArtifactError(f"URL outside configured source: {url}")
    return url


class Acquisition:
    def __init__(self, data_dir, *, max_products=None, parent_run_id=None, synthetic=False):
        if max_products is not None and (type(max_products) is not int or max_products < 1):
            raise ArtifactError("max_products must be a positive integer")
        self.run_id = new_id("run")
        self.directory = stage_path(data_dir, "runs", self.run_id)
        self.directory.mkdir(parents=True, exist_ok=False)
        (self.directory / "documents").mkdir()
        for name in ("manifest.jsonl", "journal.jsonl", "errors.jsonl"):
            exclusive_bytes(self.directory / name, b"")
        self.max_products = max_products
        self.discovered = {}
        self.scheduled = set()
        self.completed = set()
        self.documents = {}
        self.captured_urls = {}
        self.failures = 0
        self.limited = False
        self.metadata = {
            "schema_version": SCHEMA_VERSION,
            "app_version": __version__,
            "run_id": self.run_id,
            "source": SOURCE,
            "parent_run_id": parent_run_id,
            "scope": "recovery" if parent_run_id else "catalog",
            "synthetic": synthetic,
            "status": "running",
            "started_at": timestamp(),
            "finished_at": None,
            "config": {**SETTINGS, "max_products": max_products},
        }
        write_json(self.directory / "run.json", self.metadata)

    def ensure_running(self):
        if self.metadata["status"] != "running":
            raise ArtifactError("Closed acquisitions are immutable; create a new linked run")

    def event(self, event, url, page_type, **extra):
        self.ensure_running()
        append_jsonl(
            self.directory / "journal.jsonl",
            {"at": timestamp(), "event": event, "url": url, "page_type": page_type, **extra},
        )

    @property
    def product_count(self):
        return sum(self.discovered[u] == "product" for u in self.scheduled)

    @property
    def at_limit(self):
        return self.max_products is not None and self.product_count >= self.max_products

    def schedule(self, url, page_type, *, parent_url=None):
        self.ensure_running()
        url = source_url(url)
        if page_type not in {"root", "category", "product"}:
            raise ArtifactError("Unknown page type")
        if url not in self.discovered:
            self.event("discovered", url, page_type, parent_url=parent_url)
            self.discovered[url] = page_type
        if url in self.scheduled:
            return False
        if self.at_limit:
            self.limited = True
            return False
        self.event("scheduled", url, page_type)
        self.scheduled.add(url)
        return True

    def capture(
        self,
        *,
        requested_url,
        final_url,
        body,
        encoding,
        page_type,
        http_status=200,
        content_type="text/html",
        retry_count=0,
        acquired_at=None,
    ):
        self.ensure_running()
        requested_url, final_url = source_url(requested_url), source_url(final_url)
        if requested_url not in self.scheduled:
            raise ArtifactError("Cannot capture an unscheduled URL")
        if self.discovered[requested_url] != page_type:
            raise ArtifactError("Captured page type differs from the scheduled type")
        url_hash, content_hash = digest(final_url.encode("utf-8")), digest(body)
        if final_url in self.documents:
            row = self.documents[final_url]
            if row["content_sha256"] != content_hash or row["page_type"] != page_type:
                raise ArtifactError("Conflicting bytes for an already captured final URL")
        else:
            row = {
                "schema_version": SCHEMA_VERSION,
                "run_id": self.run_id,
                "source": SOURCE,
                "document_id": url_hash,
                "requested_url": requested_url,
                "final_url": final_url,
                "url_sha256": url_hash,
                "content_sha256": content_hash,
                "size_bytes": len(body),
                "encoding": encoding,
                "page_type": page_type,
                "http_status": http_status,
                "content_type": content_type,
                "retry_count": retry_count,
                "acquired_at": acquired_at or timestamp(),
                "path": f"documents/{url_hash}.html",
            }
            exclusive_bytes(safe_path(self.directory, row["path"]), body)
            # A crash between these two writes leaves a detectable orphan, never a false receipt.
            append_jsonl(self.directory / "manifest.jsonl", row)
            self.documents[final_url] = row
        self.captured_urls[requested_url] = row["document_id"]
        return row

    def success(self, url, page_type):
        if url not in self.captured_urls:
            raise ArtifactError("Cannot complete a URL without a confirmed document")
        self.event("completed", url, page_type, document_id=self.captured_urls[url])
        self.completed.add(url)

    def failure(self, url, page_type, code, message):
        self.ensure_running()
        self.failures += 1
        append_jsonl(
            self.directory / "errors.jsonl",
            {
                "at": timestamp(),
                "url": url,
                "page_type": page_type,
                "code": code,
                "message": str(message),
            },
        )
        self.event("failed", url, page_type, code=code)

    def finish(self, reason="finished", *, stats=None):
        if self.metadata["status"] != "running":
            return self.metadata
        pending = self.scheduled - self.completed
        if reason in {"shutdown", "cancelled", "interrupted"}:
            status = "interrupted"
        elif reason != "finished" or self.failures or pending or not self.documents:
            status = "failed"
        elif self.limited or self.at_limit or self.metadata["parent_run_id"]:
            status = "limited"
        else:
            status = "complete"
        finalized = dict(self.metadata)
        finalized.update(
            status=status,
            finished_at=timestamp(),
            close_reason=reason,
            counts={
                "discovered": len(self.discovered),
                "scheduled": len(self.scheduled),
                "products_scheduled": self.product_count,
                "documents": len(self.documents),
                "products_saved": sum(r["page_type"] == "product" for r in self.documents.values()),
                "completed": len(self.completed),
                "pending_scheduled": len(pending),
                "unscheduled": len(self.discovered.keys() - self.scheduled),
                "failures": self.failures,
            },
            stats=stats or {},
            outputs={
                n: file_hash(self.directory / n)
                for n in ("manifest.jsonl", "journal.jsonl", "errors.jsonl")
            },
        )
        write_json(self.directory / "run.json", finalized, replace=True)
        self.metadata = finalized
        return self.metadata


def inspect_run(data_dir, run_id):
    """Read-only crash inspection; tolerates a truncated journal/manifest tail."""
    directory = stage_path(data_dir, "runs", run_id)
    metadata = read_json(safe_path(directory, "run.json"))
    if metadata["run_id"] != run_id or metadata["schema_version"] != SCHEMA_VERSION:
        raise ArtifactError("Invalid run metadata")
    discovered, completed, referenced, errors = {}, set(), set(), []
    confirmed, confirmed_ids, completed_ids = set(), set(), {}
    for line, event, error in iter_jsonl(safe_path(directory, "journal.jsonl")):
        try:
            if error:
                raise ArtifactError(error)
            if event.get("event") == "discovered":
                if event["page_type"] not in {"root", "category", "product"}:
                    raise ArtifactError("Unknown journal page type")
                discovered[source_url(event["url"])] = event["page_type"]
            elif event.get("event") == "completed":
                completed.add(source_url(event["url"]))
                completed_ids[event["url"]] = event.get("document_id")
        except (ValueError, KeyError, TypeError) as exc:
            errors.append({"file": "journal.jsonl", "line": line, "error": str(exc)})
    for line, row, error in iter_jsonl(safe_path(directory, "manifest.jsonl")):
        if error:
            errors.append({"file": "manifest.jsonl", "line": line, "error": error})
            continue
        try:
            path = safe_path(directory, row["path"])
            referenced.add(row["path"])
            if path.stat().st_size != row["size_bytes"] or file_hash(path) != row["content_sha256"]:
                raise ArtifactError("Document integrity mismatch")
            confirmed.add(source_url(row["requested_url"]))
            confirmed.add(source_url(row["final_url"]))
            confirmed_ids.add(row["document_id"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            completed.discard(row.get("requested_url"))
            errors.append({"file": "manifest.jsonl", "line": line, "error": str(exc)})
    completed = {
        url for url in completed if url in confirmed or completed_ids.get(url) in confirmed_ids
    }
    documents = safe_path(directory, "documents")
    orphans = sorted(
        p.relative_to(directory).as_posix()
        for p in documents.iterdir()
        if p.relative_to(directory).as_posix() not in referenced
    )
    return {
        "run_id": run_id,
        "status": metadata["status"],
        "scope": metadata["scope"],
        "pending": [
            {"url": u, "page_type": k} for u, k in discovered.items() if u not in completed
        ],
        "orphans": orphans,
        "errors": errors,
    }
