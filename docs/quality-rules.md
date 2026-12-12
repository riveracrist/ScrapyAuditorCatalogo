# Quality rules, version 1.0.0

Critical issues reject a representative record; warnings accept it while excluding invalid optional values from affected indicators. Duplicates are always rejected, regardless of their own business validity. Issues are cumulative.

| Code | Severity | Trigger |
| --- | --- | --- |
| `REQUIRED_FIELD` | critical | Missing/blank/non-text UPC, name or category |
| `UPC_INVALID` | critical | Present UPC is not exactly 16 hexadecimal characters |
| `PRICE_INVALID` | critical | Price cannot be parsed, exceeds integer-pence capacity, has excess fractional precision, or is not positive |
| `CURRENCY_INVALID` | critical | Currency is absent/unrecognized or differs from GBP |
| `URL_INVALID` | critical | Product URL is not HTTP(S) on the configured source, contains credentials or whitespace, or is malformed |
| `ACQUIRED_AT_INVALID` | critical | Acquisition timestamp is missing, invalid or lacks a timezone |
| `ACQUIRED_AT_FUTURE` | critical | Timestamp is more than five minutes later than the recorded evaluation clock |
| `ACQUIRED_AT_STALE` | warning | Timestamp is older than the configured `max_age_days`; disabled by default |
| `SCHEMA_INVALID` | critical | Raw schema version is unsupported |
| `SOURCE_INVALID` | critical | Source identifier differs from Books to Scrape |
| `TRACE_INVALID` | critical | Invalid or inconsistent run/parse/document identity, document URL hash/path, content hash, manifest line or parser version |
| `OPTIONAL_TYPE_INVALID` | warning | A present optional raw field has a non-text type |
| `IMAGE_URL_INVALID` | warning | Resolved image URL is malformed, unsafe or non-text |
| `RATING_INVALID` | warning | Raw rating is not a star-rating class with exactly one recognized One–Five token |
| `REVIEWS_INVALID` | warning | Reviews are not a nonnegative integer of supported size |
| `AVAILABILITY_INVALID` | warning | Availability text is not a supported in-stock/out-of-stock form |
| `STOCK_INVALID` | warning | A supplied stock count is not a supported nonnegative integer |
| `STOCK_AVAILABILITY_CONFLICT` | warning | Stock positivity and availability disagree; both fields are excluded from metrics |
| `TAX_COMPONENT_INVALID` | warning | Supplied tax/ex-tax amount is invalid, negative or has a different currency |
| `PRICE_TAX_CONFLICT` | warning | Valid same-currency tax plus ex-tax price differs from the inclusive price |
| `DUPLICATE` | warning on a rejected duplicate | Another row wins source/UPC representative selection |
| `RAW_JSON_INVALID` | critical and operational | A physical raw line is not a valid JSON object |

Money accepts a currency symbol/code followed by a decimal with at most two fractional digits. GBP, £, USD, $, EUR and € can be recognized, but only GBP is accepted under this source contract. Text normalization uses NFC and collapses whitespace; it does not title-case or lowercase book names. Conversion failures are distinguishable from nulls through issues, and distinguishable from valid zero through normalized values.

Missing optional fields are not themselves warnings. Present invalid optional values are recorded with their originals, normalized to null and omitted from relevant statistics. A valid inclusive price remains eligible for price statistics when a separate tax-component warning occurs.

Deduplication only groups valid UPCs. Missing or invalid UPCs never collapse into one “null” product. Rank representatives by their issues before adding the duplicate issue. If all rows in a duplicate group are invalid, the least-bad row is the invalid representative and every other row references it as a duplicate.

The audit's evaluation clock is saved, making freshness decisions explainable after time has passed. Regenerating a report preserves those decisions; run a new audit to evaluate them at a new time.
