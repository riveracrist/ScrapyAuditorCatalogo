"""Regenerate self-contained reports exclusively from finalized audit artifacts."""

from html import escape

from .core import (
    ArtifactError,
    atomic_bytes,
    file_hash,
    iter_jsonl,
    output_hashes,
    read_json,
    safe_path,
    stage_path,
    timestamp,
    verify_outputs,
    write_json,
)


def display(value):
    return "N/A" if value is None else str(value)


def table(caption, headers, rows):
    head = "".join(f'<th scope="col">{escape(str(h))}</th>' for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(display(cell))}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return (
        f"<table><caption>{escape(caption)}</caption><thead><tr>{head}</tr></thead>"
        f"<tbody>{body}</tbody></table>"
    )


def render_html(audit, summary, samples):
    counts = summary["counts"]
    total = counts["raw_lines"]
    labels = ("valid", "warning", "invalid", "duplicate")
    bars = []
    for index, label in enumerate(labels):
        width = 460 * counts[label] / total if total else 0
        y = 30 + index * 48
        bars.append(
            f'<text x="0" y="{y + 18}">{label.title()}</text>'
            f'<rect class="{label}" x="115" y="{y}" width="{width:.2f}" height="26" rx="3"/>'
            f'<text x="590" y="{y + 18}">{counts[label]}</text>'
        )
    completeness = table(
        "Completeness across all audited records",
        ("Field", "Present", "Total", "%"),
        [
            (field, value["present"], value["total"], value["pct"])
            for field, value in summary["completeness"].items()
        ],
    )
    business = summary["business"]
    prices = table(
        "Prices of accepted products",
        ("Currency", "Count", "Min", "Mean", "Max", "Sum"),
        [
            (currency, group["count"], group["min"], group["mean"], group["max"], group["sum"])
            for currency, group in business["prices_by_currency"].items()
        ],
    )
    categories = table(
        "Accepted products by category",
        ("Category", "Count"),
        sorted(business["categories"].items(), key=lambda pair: (-pair[1], pair[0])),
    )
    issues = table(
        "All issues, including rejected and duplicate records",
        ("Code", "Count"),
        sorted(summary["issue_codes"].items(), key=lambda pair: (-pair[1], pair[0])),
    )
    examples = table(
        "First 20 rejected records in source order",
        ("Raw line", "Name", "Classification", "Representative"),
        [
            (r["raw_line"], r["name"], r["classification"], r["representative_raw_line"])
            for r in samples
        ],
    )
    indicators = table(
        "Indicators from accepted records with valid field values",
        ("Indicator", "Value", "Eligible count"),
        [
            ("Mean rating", business["mean_rating"], business["rated_count"]),
            ("Total stock", business["total_stock"], business["stock_count"]),
            ("In stock (%)", business["in_stock_pct"], sum(business["availability"].values())),
            ("Total reviews", business["total_reviews"], business["reviews_count"]),
        ],
    )
    status = escape(audit["status"])
    scope = "Synthetic offline fixtures" if audit["synthetic"] else escape(audit["scope"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Catalog audit · {escape(audit["audit_id"])}</title>
<style>
:root{{color-scheme:light; font-family:system-ui,sans-serif; color:#192f3c; background:#f4f6f3}}
body{{max-width:1080px; margin:auto; padding:36px 24px; line-height:1.55}}
h1{{font-size:clamp(2rem,5vw,3.5rem); line-height:1.1; margin-bottom:16px}} h2{{margin-top:2.5rem}}
.eyebrow{{text-transform:uppercase; letter-spacing:.12em; color:#336052}}
.notice{{border-left:4px solid #a16b12; padding:14px 20px; background:#fff5dc}}
.cards{{display:flex; flex-wrap:wrap; gap:16px; margin:28px 0}}
.card{{background:white; border:1px solid #d5ddd4; border-radius:8px;
padding:18px; min-width:160px}}
.card strong{{display:block; font-size:2rem}}
table{{border-collapse:collapse; width:100%; margin:24px 0; background:white}}
caption{{text-align:left; font-weight:650; padding:12px 0}}
th,td{{text-align:left; padding:10px; border-bottom:1px solid #d5ddd4; overflow-wrap:anywhere}}
th{{background:#e4ece7}} svg{{width:100%; max-width:670px; height:auto}}
svg text{{fill:#192f3c; font-size:16px}}
.valid{{fill:#28745e}} .warning{{fill:#ac790d}} .invalid{{fill:#b34b42}} .duplicate{{fill:#596a98}}
code{{overflow-wrap:anywhere}} footer{{margin-top:40px; font-size:.9rem; color:#465b64}}
@media(max-width:600px){{body{{padding:20px 12px}} th,td{{padding:6px; font-size:.85rem}}}}
</style></head><body>
<p class="eyebrow">Scrapy Catalog Auditor · {scope}</p><h1>Catalog quality, with evidence.</h1>
<p>Audit <code>{escape(audit["audit_id"])}</code><br>Run <code>{escape(audit["run_id"])}</code><br>
Parse <code>{escape(audit["parse_id"])}</code></p>
<p class="notice">Audit status: <strong>{status}</strong>.
Acquisition status: {escape(audit["acquisition_status"])}.
Coverage is limited to the saved input. Zero documents do not establish an empty catalog.
Books to Scrape contains demonstration data; commercial values have no real-world meaning.</p>
<div class="cards"><div class="card">Audited<strong>{total}</strong></div>
<div class="card">Accepted<strong>{counts["accepted"]}</strong></div>
<div class="card">Rejected<strong>{counts["rejected"]}</strong></div>
<div class="card">Acceptance
<strong>{display(summary["acceptance_pct"])}{"%" if total else ""}</strong></div></div>
<h2>Quality classification</h2>
<svg viewBox="0 0 650 235" role="img" aria-labelledby="chart-title chart-desc">
<title id="chart-title">Exclusive quality classifications</title>
<desc id="chart-desc">Counts are also provided in the following table.
Duplicates take precedence over invalid, warning and valid.</desc>
{"".join(bars)}</svg>
{table("Classification totals", ("Classification", "Count"), [(k, counts[k]) for k in labels])}
{issues}<h2>Completeness</h2>
<p>Presence is measured before business validation. Missing values remain null.</p>
{completeness}<h2>Accepted catalog</h2>{prices}{categories}{indicators}
<h2>Rejected records</h2>{examples}
<footer>Rules {escape(audit["rules_version"])} ·
Evaluated {escape(audit["config"]["evaluated_at"])}.
This report is generated from saved audit results. Regeneration does not execute quality rules.
No external assets, scripts, fonts or network requests are required.
N/A means no eligible denominator.</footer>
</body></html>"""


def generate_report(data_dir, reports_dir, audit_id):
    source = stage_path(data_dir, "audits", audit_id)
    audit = read_json(safe_path(source, "audit.json"))
    if audit["audit_id"] != audit_id or audit["status"] not in {"complete", "partial"}:
        raise ArtifactError("Audit is not finalized")
    verify_outputs(source, audit)
    summary = read_json(safe_path(source, "summary.json"))
    samples = []
    for _, row, error in iter_jsonl(safe_path(source, "rejected.jsonl")):
        if error:
            raise ArtifactError(error)
        samples.append(row)
        if len(samples) == 20:
            break
    destination = safe_path(reports_dir, audit_id)
    destination.mkdir(parents=True, exist_ok=True)
    receipt = {
        "audit_id": audit_id,
        "audit_sha256": file_hash(source / "audit.json"),
        "status": "running",
        "generated_at": timestamp(),
        "source_status": audit["status"],
    }
    write_json(safe_path(destination, "report.json"), receipt, replace=True)
    try:
        atomic_bytes(
            safe_path(destination, "report.html"),
            render_html(audit, summary, samples).encode("utf-8"),
        )
        lines = [
            "# Catalog audit",
            "",
            f"Audit: `{audit_id}`",
            "",
            f"Status: {audit['status']}",
            f"Acquisition status: {audit['acquisition_status']}",
            f"Synthetic: {audit['synthetic']}",
            "",
            "| Classification | Count |",
            "| --- | ---: |",
            *[
                f"| {k} | {summary['counts'][k]} |"
                for k in ("valid", "warning", "invalid", "duplicate")
            ],
            "",
            f"Acceptance: {display(summary['acceptance_pct'])}%"
            if summary["counts"]["raw_lines"]
            else "Acceptance: N/A",
            "",
            "Zero documents do not establish an empty catalog. "
            "See report.html for full indicators.",
        ]
        atomic_bytes(safe_path(destination, "report.md"), ("\n".join(lines) + "\n").encode("utf-8"))
        receipt.update(
            status="complete", outputs=output_hashes(destination, ("report.html", "report.md"))
        )
    except BaseException as exc:
        receipt.update(status="failed", error=str(exc))
        raise
    finally:
        write_json(safe_path(destination, "report.json"), receipt, replace=True)
    return {**receipt, "path": str(destination / "report.html")}
