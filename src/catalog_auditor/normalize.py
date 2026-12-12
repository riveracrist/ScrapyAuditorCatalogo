"""Pure business normalization and stable, field-level quality rules."""

import re
import unicodedata
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from . import SCHEMA_VERSION, SOURCE
from .core import ArtifactError, digest, identifier

FIELDS = (
    "upc",
    "name",
    "category",
    "price",
    "currency",
    "url",
    "acquired_at",
    "description",
    "image_url",
    "rating",
    "availability",
    "stock",
    "reviews",
)
RAW_FIELDS = {
    "upc": "upc_raw",
    "name": "name_raw",
    "category": "category_raw",
    "price": "price_raw",
    "currency": "price_raw",
    "url": "url",
    "acquired_at": "acquired_at",
    "description": "description_raw",
    "image_url": "image_url_raw",
    "rating": "rating_raw",
    "availability": "availability_raw",
    "stock": "availability_raw",
    "reviews": "reviews_raw",
}
MAX_PENCE = 2**63 - 1


def text(value):
    if not isinstance(value, str):
        return None
    value = " ".join(unicodedata.normalize("NFC", value).split())
    return value or None


def money(value):
    value = text(value)
    if not value:
        return None, None
    match = re.fullmatch(r"(£|GBP|USD|EUR|\$|€)\s*([+-]?\d+(?:\.\d{1,2})?)", value)
    if not match:
        return None, None
    currency = {"£": "GBP", "$": "USD", "€": "EUR"}.get(match[1], match[1])
    try:
        number = Decimal(match[2])
        if not number.is_finite() or abs(number) * 100 > MAX_PENCE:
            return None, currency
        return number.quantize(Decimal("0.01")), currency
    except InvalidOperation:
        return None, currency


def valid_url(value, *, source_only=False):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return False
    try:
        url = urlsplit(value)
        # Accessing port validates malformed/out-of-range port strings as well.
        port = url.port
        return bool(
            url.scheme in {"http", "https"}
            and url.hostname
            and (port is None or 0 < port <= 65535)
            and not url.username
            and not url.password
            and (not source_only or url.netloc == SOURCE)
        )
    except ValueError:
        return False


def audit_record(raw, *, raw_line, parse_id, run_id, now, max_age_days=None):
    issues = []

    def issue(code, field, *, severity="critical", original=None):
        if original is None:
            original = raw.get(RAW_FIELDS.get(field, field))
        issues.append({"code": code, "field": field, "severity": severity, "original": original})

    record = {f: None for f in FIELDS}
    record.update(
        raw_line=raw_line,
        parse_id=parse_id,
        run_id=run_id,
        source=raw.get("source"),
        document_id=raw.get("document_id"),
        content_sha256=raw.get("content_sha256"),
        manifest_line=raw.get("manifest_line"),
        document_path=raw.get("document_path"),
    )
    for field in ("upc", "name", "category", "description"):
        record[field] = text(raw.get(RAW_FIELDS[field]))
    for field in ("upc", "name", "category"):
        if record[field] is None:
            issue("REQUIRED_FIELD", field)
    if record["upc"]:
        if not re.fullmatch(r"[0-9a-fA-F]{16}", record["upc"]):
            issue("UPC_INVALID", "upc")
            record["upc"] = None
        else:
            record["upc"] = record["upc"].lower()
    price, currency = money(raw.get("price_raw"))
    if price is None or price <= 0:
        issue("PRICE_INVALID", "price")
    else:
        record["price"] = str(price)
    if currency != "GBP":
        issue("CURRENCY_INVALID", "currency")
    record["currency"] = currency
    record["url"] = text(raw.get("url"))
    if not valid_url(record["url"], source_only=True):
        issue("URL_INVALID", "url")
    try:
        acquired = datetime.fromisoformat(raw.get("acquired_at", "").replace("Z", "+00:00"))
        if acquired.tzinfo is None:
            raise ValueError("Timezone required")
        acquired = acquired.astimezone(UTC)
        record["acquired_at"] = acquired.isoformat().replace("+00:00", "Z")
        if acquired > now + timedelta(minutes=5):
            issue("ACQUIRED_AT_FUTURE", "acquired_at")
        elif max_age_days is not None and now - acquired > timedelta(days=max_age_days):
            issue("ACQUIRED_AT_STALE", "acquired_at", severity="warning")
    except (ValueError, AttributeError, TypeError, OverflowError):
        issue("ACQUIRED_AT_INVALID", "acquired_at")

    if raw.get("schema_version") != SCHEMA_VERSION:
        issue("SCHEMA_INVALID", "schema_version")
    if raw.get("source") != SOURCE:
        issue("SOURCE_INVALID", "source")
    trace_valid = raw.get("parse_id") == parse_id and raw.get("run_id") == run_id
    try:
        identifier(raw.get("parse_id"))
        identifier(raw.get("run_id"))
        if not isinstance(raw.get("parser_version"), str) or not raw["parser_version"]:
            trace_valid = False
        if not isinstance(raw.get("document_id"), str) or not re.fullmatch(
            r"[0-9a-f]{64}", raw["document_id"]
        ):
            trace_valid = False
        elif raw["document_id"] != digest(str(raw.get("url", "")).encode("utf-8")):
            trace_valid = False
        if not isinstance(raw.get("content_sha256"), str) or not re.fullmatch(
            r"[0-9a-f]{64}", raw["content_sha256"]
        ):
            trace_valid = False
        if raw.get("document_path") != f"documents/{raw.get('document_id')}.html":
            trace_valid = False
        if type(raw.get("manifest_line")) is not int or raw["manifest_line"] < 1:
            trace_valid = False
    except ArtifactError:
        trace_valid = False
    if not trace_valid:
        issue("TRACE_INVALID", "document_id")

    # Present but non-text optional values are warnings; absence remains optional.
    for field in ("description", "image_url", "rating", "availability", "reviews"):
        original = raw.get(RAW_FIELDS[field])
        if original is not None and not isinstance(original, str):
            issue("OPTIONAL_TYPE_INVALID", field, severity="warning")

    image = text(raw.get("image_url"))
    if raw.get("image_url") is not None and not isinstance(raw["image_url"], str):
        issue("IMAGE_URL_INVALID", "image_url", severity="warning", original=raw["image_url"])
    if image:
        if valid_url(image):
            record["image_url"] = image
        else:
            issue("IMAGE_URL_INVALID", "image_url", severity="warning")
    rating = text(raw.get("rating_raw"))
    if rating:
        tokens = rating.split()
        ratings = [
            i for i, word in enumerate(("One", "Two", "Three", "Four", "Five"), 1) if word in tokens
        ]
        if len(ratings) == 1 and "star-rating" in tokens:
            record["rating"] = ratings[0]
        else:
            issue("RATING_INVALID", "rating", severity="warning")
    reviews = text(raw.get("reviews_raw"))
    if reviews:
        if re.fullmatch(r"\d{1,18}", reviews):
            record["reviews"] = int(reviews)
        else:
            issue("REVIEWS_INVALID", "reviews", severity="warning")
    availability = text(raw.get("availability_raw"))
    if availability:
        match = re.fullmatch(r"(In stock|Out of stock)(?:\s*\(([^()]*) available\))?", availability)
        if not match:
            issue("AVAILABILITY_INVALID", "availability", severity="warning")
        else:
            record["availability"] = match[1] == "In stock"
            if match[2] is not None:
                if re.fullmatch(r"\d{1,18}", match[2]):
                    record["stock"] = int(match[2])
                else:
                    issue("STOCK_INVALID", "stock", severity="warning")
            if record["stock"] is not None and record["availability"] != (record["stock"] > 0):
                issue("STOCK_AVAILABILITY_CONFLICT", "stock", severity="warning")
                # Both fields are ambiguous and must be excluded from affected indicators.
                record["stock"] = record["availability"] = None
    excl, excl_currency = money(raw.get("price_excl_tax_raw"))
    tax, tax_currency = money(raw.get("tax_raw"))
    for field, value, cur in (
        ("price_excl_tax_raw", excl, excl_currency),
        ("tax_raw", tax, tax_currency),
    ):
        if raw.get(field) is not None and (value is None or value < 0 or cur != currency):
            issue("TAX_COMPONENT_INVALID", field, severity="warning")
    if price is not None and excl is not None and tax is not None:
        if currency == excl_currency == tax_currency and excl + tax != price:
            issue("PRICE_TAX_CONFLICT", "price", severity="warning")
    return record, issues
