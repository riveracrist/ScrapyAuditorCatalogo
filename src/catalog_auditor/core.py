"""Shared identities, confined paths, durable writes and strict JSON."""

import hashlib
import json
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path


class ArtifactError(ValueError):
    """Untrusted or inconsistent artifact; an operational failure."""


def utcnow():
    return datetime.now(UTC)


def timestamp():
    return utcnow().isoformat().replace("+00:00", "Z")


def new_id(prefix):
    return f"{prefix}_{utcnow():%Y%m%dT%H%M%S%fZ}_{uuid.uuid4().hex[:12]}"


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", value):
        raise ArtifactError("Identifier must be 1–96 ASCII letters, digits, underscores or hyphens")
    return value


def root_path(root):
    path = Path(root).absolute()
    for part in [path, *path.parents]:
        if part.is_symlink():
            raise ArtifactError(f"Symlink is not allowed: {part}")
    return path.resolve()


def safe_path(root, relative):
    root = root_path(root)
    if not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative:
        raise ArtifactError("Expected a portable relative artifact path")
    rel = Path(relative)
    if rel.is_absolute() or any(p in {".", "..", ""} for p in relative.split("/")):
        raise ArtifactError(f"Unsafe artifact path: {relative}")
    path = root
    for part in rel.parts:
        path = path / part
        if path.is_symlink():
            raise ArtifactError(f"Symlink is not allowed: {path}")
    if not path.resolve().is_relative_to(root):
        raise ArtifactError("Artifact escapes its root")
    return path


def stage_path(data_dir, stage, stage_id):
    return safe_path(data_dir, f"{stage}/{identifier(stage_id)}")


def digest(body):
    return hashlib.sha256(body).hexdigest()


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _reject_constant(value):
    raise ArtifactError(f"Non-finite JSON number: {value}")


def loads(value):
    return json.loads(value, parse_constant=_reject_constant)


def read_json(path):
    return loads(Path(path).read_text(encoding="utf-8"))


def iter_jsonl(path):
    """Yield every physical line, including malformed/empty lines, with its position."""
    with Path(path).open("rb") as stream:
        for position, line in enumerate(stream, 1):
            try:
                value = loads(line)
                if not isinstance(value, dict):
                    raise ArtifactError("JSONL record must be an object")
                yield position, value, None
            except (ValueError, UnicodeError) as exc:
                yield position, None, str(exc)


def exclusive_bytes(path, body):
    path = Path(path)
    root_path(path.parent)
    if path.is_symlink():
        raise ArtifactError("Refusing symlink destination")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())


def atomic_bytes(path, body):
    """Only metadata and derived reports may be replaced."""
    path = Path(path)
    root_path(path.parent)
    if path.is_symlink():
        raise ArtifactError("Refusing symlink destination")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        exclusive_bytes(temp, body)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path, value, *, replace=False):
    writer = atomic_bytes if replace else exclusive_bytes
    writer(path, (dumps(value) + "\n").encode("utf-8"))


def append_jsonl(path, value):
    path = Path(path)
    root_path(path.parent)
    if path.is_symlink():
        raise ArtifactError("Refusing symlink journal")
    with path.open("ab") as stream:
        stream.write((dumps(value) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())


def verify_outputs(directory, metadata):
    for name, expected in metadata["outputs"].items():
        if file_hash(safe_path(directory, name)) != expected:
            raise ArtifactError(f"Artifact hash mismatch: {name}")


def output_hashes(directory, names):
    return {name: file_hash(safe_path(directory, name)) for name in names}
