from datetime import UTC, datetime
from decimal import Decimal

import pytest

from catalog_auditor.normalize import audit_record, money

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def evaluate(raw, **kwargs):
    return audit_record(
        raw, raw_line=1, parse_id="parse_test", run_id="run_test", now=NOW, **kwargs
    )


def test_normalization_keeps_case_precision_and_zero(raw_record):
    record, issues = evaluate(raw_record)
    assert not issues
    assert record["name"] == "A Synthetic Café Book"
    assert record["price"] == "51.77"
    assert record["reviews"] == 0
    assert record["stock"] == 22
    assert record["rating"] == 3
    assert record["availability"] is True


@pytest.mark.parametrize(
    "raw,expected",
    [("£0.10", Decimal("0.10")), ("GBP 12.3", Decimal("12.30")), ("£-1", Decimal("-1.00"))],
)
def test_money_precision(raw, expected):
    assert money(raw) == (expected, "GBP")


@pytest.mark.parametrize("raw", ["£NaN", "£Infinity", "£0.001", "12.00", "£9" + "0" * 30, [], True])
def test_bad_money(raw):
    assert money(raw)[0] is None


def test_optional_absence_does_not_reject(raw_record):
    for field in (
        "description_raw",
        "image_url_raw",
        "image_url",
        "rating_raw",
        "availability_raw",
        "reviews_raw",
        "tax_raw",
        "price_excl_tax_raw",
    ):
        raw_record[field] = None
    record, issues = evaluate(raw_record)
    assert not issues
    assert all(record[f] is None for f in ("rating", "stock", "reviews", "availability"))


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("upc_raw", "bad", "UPC_INVALID"),
        ("upc_raw", None, "REQUIRED_FIELD"),
        ("name_raw", "  ", "REQUIRED_FIELD"),
        ("price_raw", "£0", "PRICE_INVALID"),
        ("price_raw", "$10", "CURRENCY_INVALID"),
        ("schema_version", "999", "SCHEMA_INVALID"),
        ("acquired_at", "2026-01-03T00:00:00Z", "ACQUIRED_AT_FUTURE"),
        ("acquired_at", "2026-01-01", "ACQUIRED_AT_INVALID"),
        ("acquired_at", None, "ACQUIRED_AT_INVALID"),
        ("url", "javascript:alert(1)", "URL_INVALID"),
        ("document_path", "../bad", "TRACE_INVALID"),
        ("document_id", "b" * 64, "TRACE_INVALID"),
    ],
)
def test_critical_rules(raw_record, field, value, code):
    raw_record[field] = value
    _, issues = evaluate(raw_record)
    assert any(i["code"] == code and i["severity"] == "critical" for i in issues)


@pytest.mark.parametrize(
    "field,value,code,normalized",
    [
        ("rating_raw", "star-rating Six", "RATING_INVALID", "rating"),
        ("reviews_raw", "-1", "REVIEWS_INVALID", "reviews"),
        ("availability_raw", "In stock (-1 available)", "STOCK_INVALID", "stock"),
        ("availability_raw", "unknown", "AVAILABILITY_INVALID", "availability"),
        ("availability_raw", "Out of stock (4 available)", "STOCK_AVAILABILITY_CONFLICT", "stock"),
        ("image_url", "javascript:alert(1)", "IMAGE_URL_INVALID", "image_url"),
        ("image_url", 42, "IMAGE_URL_INVALID", "image_url"),
        ("image_url", "https://example.com:invalid/image.jpg", "IMAGE_URL_INVALID", "image_url"),
    ],
)
def test_optional_invalid_warns_and_excludes(raw_record, field, value, code, normalized):
    raw_record[field] = value
    record, issues = evaluate(raw_record)
    assert record[normalized] is None
    assert all(i["severity"] == "warning" for i in issues)
    assert code in {i["code"] for i in issues}


def test_staleness_is_opt_in_and_future_grace(raw_record):
    assert not evaluate(raw_record)[1]
    assert evaluate(raw_record, max_age_days=0)[1][0]["code"] == "ACQUIRED_AT_STALE"
    raw_record["acquired_at"] = "2026-01-02T00:05:00Z"
    assert not evaluate(raw_record)[1]


def test_tax_consistency_warning_preserves_original(raw_record):
    raw_record["tax_raw"] = "£2.00"
    _, issues = evaluate(raw_record)
    assert issues == [
        {
            "code": "PRICE_TAX_CONFLICT",
            "field": "price",
            "severity": "warning",
            "original": "£51.77",
        }
    ]
