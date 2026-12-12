import pytest

from catalog_auditor.acquisition import Acquisition, inspect_run, source_url
from catalog_auditor.core import (
    ArtifactError,
    atomic_bytes,
    digest,
    exclusive_bytes,
    identifier,
    iter_jsonl,
    new_id,
    read_json,
    safe_path,
)

URL = "https://books.toscrape.com/catalogue/synthetic/index.html"


def capture(acquisition, body=b"original bytes\x00\xff"):
    acquisition.schedule(URL, "product")
    return acquisition.capture(
        requested_url=URL,
        final_url=URL,
        body=body,
        encoding="utf-8",
        page_type="product",
    )


def test_capture_exact_bytes_hash_and_no_overwrite(tmp_path):
    acquisition = Acquisition(tmp_path)
    row = capture(acquisition)
    assert (acquisition.directory / row["path"]).read_bytes() == b"original bytes\x00\xff"
    assert row["content_sha256"] == digest(b"original bytes\x00\xff")
    assert row["url_sha256"] == digest(URL.encode())
    assert capture(acquisition) == row
    with pytest.raises(ArtifactError, match="Conflicting"):
        capture(acquisition, b"changed")
    assert len(list(iter_jsonl(acquisition.directory / "manifest.jsonl"))) == 1
    acquisition.success(URL, "product")
    assert acquisition.finish()["status"] == "complete"


def test_failed_document_write_never_enters_manifest(tmp_path, monkeypatch):
    acquisition = Acquisition(tmp_path)

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("catalog_auditor.acquisition.exclusive_bytes", fail)
    with pytest.raises(OSError):
        capture(acquisition)
    assert (acquisition.directory / "manifest.jsonl").read_bytes() == b""


def test_manifest_write_interruption_exposes_orphan_and_pending(tmp_path, monkeypatch):
    acquisition = Acquisition(tmp_path)
    acquisition.schedule(URL, "product")

    def fail(*args):
        raise OSError("interrupted")

    monkeypatch.setattr("catalog_auditor.acquisition.append_jsonl", fail)
    with pytest.raises(OSError):
        capture(acquisition)
    inspection = inspect_run(tmp_path, acquisition.run_id)
    assert len(inspection["orphans"]) == 1
    assert inspection["pending"] == [{"url": URL, "page_type": "product"}]


def test_unique_scheduling_cap_and_retry_does_not_consume_slot(tmp_path):
    acquisition = Acquisition(tmp_path, max_products=1)
    assert acquisition.schedule(URL, "product")
    assert not acquisition.schedule(URL, "product")
    assert acquisition.product_count == 1
    assert not acquisition.schedule(URL.replace("synthetic", "second"), "product")
    capture(acquisition)
    acquisition.success(URL, "product")
    result = acquisition.finish()
    assert result["status"] == "limited"
    assert result["counts"]["products_scheduled"] == 1
    assert result["counts"]["unscheduled"] == 1


@pytest.mark.parametrize("reason,status", [("finished", "failed"), ("shutdown", "interrupted")])
def test_pending_never_complete(tmp_path, reason, status):
    acquisition = Acquisition(tmp_path)
    capture(acquisition)
    assert acquisition.finish(reason)["status"] == status


def test_recovery_is_linked_and_limited(tmp_path):
    old = Acquisition(tmp_path)
    old.schedule(URL, "product")
    old.finish("shutdown")
    before = (old.directory / "run.json").read_bytes()
    new = Acquisition(tmp_path, parent_run_id=old.run_id)
    capture(new)
    new.success(URL, "product")
    result = new.finish()
    assert result["status"] == "limited"
    assert result["scope"] == "recovery"
    assert before == (old.directory / "run.json").read_bytes()


def test_empty_acquisition_not_empty_catalog(tmp_path):
    assert Acquisition(tmp_path).finish()["status"] == "failed"


def test_success_requires_confirmed_capture(tmp_path):
    acquisition = Acquisition(tmp_path)
    acquisition.schedule(URL, "product")
    with pytest.raises(ArtifactError, match="confirmed document"):
        acquisition.success(URL, "product")


def test_failed_final_metadata_write_cannot_announce_completion(tmp_path, monkeypatch):
    acquisition = Acquisition(tmp_path)
    capture(acquisition)
    acquisition.success(URL, "product")

    def fail(*args, **kwargs):
        raise OSError("disk full during final metadata write")

    monkeypatch.setattr("catalog_auditor.acquisition.write_json", fail)
    with pytest.raises(OSError):
        acquisition.finish()
    assert acquisition.metadata["status"] == "running"
    assert read_json(acquisition.directory / "run.json")["status"] == "running"


def test_redirect_aliases_share_confirmed_document(tmp_path):
    acquisition = Acquisition(tmp_path)
    first = URL.replace("synthetic", "first-alias")
    second = URL.replace("synthetic", "second-alias")
    for url in (first, second):
        acquisition.schedule(url, "product")
        acquisition.capture(
            requested_url=url, final_url=URL, body=b"same", encoding="utf-8", page_type="product"
        )
        acquisition.success(url, "product")
    result = acquisition.finish()
    assert result["counts"]["documents"] == 1
    assert result["counts"]["completed"] == 2
    assert not inspect_run(tmp_path, acquisition.run_id)["pending"]


def test_closed_acquisition_cannot_be_mutated(tmp_path):
    acquisition = Acquisition(tmp_path)
    capture(acquisition)
    acquisition.success(URL, "product")
    metadata = acquisition.finish()
    before = (acquisition.directory / "manifest.jsonl").read_bytes()
    with pytest.raises(ArtifactError, match="immutable"):
        acquisition.schedule(URL.replace("synthetic", "another"), "product")
    with pytest.raises(ArtifactError, match="immutable"):
        capture(acquisition)
    assert acquisition.finish() == metadata
    assert (acquisition.directory / "manifest.jsonl").read_bytes() == before


def test_missing_manifest_entry_cannot_hide_pending_url(tmp_path):
    acquisition = Acquisition(tmp_path)
    capture(acquisition)
    acquisition.success(URL, "product")
    acquisition.finish()
    (acquisition.directory / "manifest.jsonl").write_bytes(b"")
    inspection = inspect_run(tmp_path, acquisition.run_id)
    assert len(inspection["pending"]) == 1
    assert len(inspection["orphans"]) == 1


@pytest.mark.parametrize(
    "path", ["../out", "/absolute", "a/../b", "a//b", "a/./b", "C:/x", "a\\b", ""]
)
def test_path_confinement(tmp_path, path):
    with pytest.raises(ArtifactError):
        safe_path(tmp_path, path)


def test_symlink_confinement(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    try:
        (root / "link").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("OS does not permit symlinks")
    with pytest.raises(ArtifactError):
        safe_path(root, "link/file")
    (root / "broken").symlink_to(tmp_path / "missing")
    with pytest.raises(ArtifactError):
        safe_path(root, "broken")


@pytest.mark.parametrize("value", ["../bad", "x.y", "", "á", "a" * 97, None])
def test_identifier_validation(value):
    with pytest.raises(ArtifactError):
        identifier(value)


def test_ids_and_exclusive_atomic_writes(tmp_path):
    assert new_id("run") != new_id("run")
    path = tmp_path / "artifact"
    exclusive_bytes(path, b"first")
    with pytest.raises(FileExistsError):
        exclusive_bytes(path, b"second")
    atomic_bytes(path, b"derived")
    assert path.read_bytes() == b"derived"


@pytest.mark.parametrize(
    "url", ["https://evil.invalid/x", "file:///x", "https://books.toscrape.com@evil.invalid/x"]
)
def test_source_confinement(url):
    with pytest.raises(ArtifactError):
        source_url(url)


def test_crash_tail_and_corruption_are_reported(tmp_path):
    acquisition = Acquisition(tmp_path)
    row = capture(acquisition)
    acquisition.success(URL, "product")
    acquisition.finish()
    (acquisition.directory / row["path"]).write_bytes(b"corrupt")
    with (acquisition.directory / "journal.jsonl").open("ab") as stream:
        stream.write(b'{"unfinished":')
    inspection = inspect_run(tmp_path, acquisition.run_id)
    assert len(inspection["errors"]) == 2
    assert len(inspection["pending"]) == 1
