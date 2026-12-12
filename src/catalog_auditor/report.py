"""Regenerate self-contained reports exclusively from finalized audit artifacts."""

# Embedded, self-contained HTML/CSS keeps the exported report portable.
# ruff: noqa: E501

import base64
import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal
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


def table(caption, headers, rows, *, table_id=None, search_label="Filter table", lang="en"):
    head = "".join(f'<th scope="col">{escape(str(h))}</th>' for h in headers)
    body = (
        "".join(
            "<tr>" + "".join(f"<td>{escape(display(cell))}</td>" for cell in row) + "</tr>"
            for row in rows
        )
        or f'<tr><td colspan="{len(headers)}">—</td></tr>'
    )
    controls = ""
    if table_id:
        controls = (
            f'<div class="table-controls"><label>{escape(search_label)}'
            f'<input type="search" data-search="{table_id}" placeholder="'
            f'{"Search…" if lang == "en" else "Buscar…"}"></label>'
            f"<label>{'Rows per page' if lang == 'en' else 'Filas por página'}"
            f'<select data-size="{table_id}"><option>10</option><option>25</option><option>50</option></select></label></div>'
        )
    return (
        f'<div class="table-block">{controls}<div class="table-wrap">'
        f'<table id="{table_id or ""}"><caption>{escape(caption)}</caption>'
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
        + (f'<nav class="pager" data-pager="{table_id}"></nav>' if table_id else "")
        + "</div>"
    )


def book_prices(source):
    """Compute display-only price details from accepted, hash-verified records."""
    by_category, extremes = {}, {}
    for _, row, error in iter_jsonl(safe_path(source, "accepted.jsonl")):
        if error:
            raise ArtifactError(error)
        if row["price"] is None or row["currency"] is None:
            continue
        price = Decimal(row["price"])
        currency = row["currency"]
        key = (row["category"], currency)
        group = by_category.setdefault(
            key, {"count": 0, "sum": Decimal(0), "min": price, "max": price}
        )
        group["count"] += 1
        group["sum"] += price
        group["min"] = min(group["min"], price)
        group["max"] = max(group["max"], price)
        low, high = extremes.get(currency, (None, None))
        if low is None or price < Decimal(low["price"]):
            low = row
        if high is None or price > Decimal(high["price"]):
            high = row
        extremes[currency] = (low, high)
    for group in by_category.values():
        group["mean"] = (group["sum"] / group["count"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    return by_category, extremes


SPANISH = {
    "Catalog quality, with evidence.": "Calidad del catálogo, con evidencia.",
    "Audited": "Auditados",
    "Accepted": "Aceptados",
    "Rejected": "Rechazados",
    "Acceptance": "Aceptación",
    "Quality classification": "Clasificación de calidad",
    "Classification totals": "Totales por clasificación",
    "Classification": "Clasificación",
    "Count": "Cantidad",
    "Valid": "Válido",
    "Warning": "Advertencia",
    "Invalid": "Inválido",
    "Duplicate": "Duplicado",
    "Completeness": "Completitud",
    "Field": "Campo",
    "Present": "Presentes",
    "Total": "Total",
    "Currency": "Moneda",
    "Min": "Mínimo",
    "Mean": "Promedio",
    "Max": "Máximo",
    "Sum": "Suma",
    "Category": "Categoría",
    "Name": "Nombre",
    "Code": "Código",
    "Raw line": "Línea original",
    "Representative": "Representante",
    "Indicator": "Indicador",
    "Value": "Valor",
    "Eligible count": "Cantidad válida",
    "Mean rating": "Valoración promedio",
    "Total stock": "Existencias totales",
    "In stock (%)": "En existencia (%)",
    "Total reviews": "Reseñas totales",
    "Accepted catalog": "Catálogo aceptado",
    "Other indicators": "Otros indicadores",
    "Rejected records": "Registros rechazados",
    "Audit status": "Estado de la auditoría",
    "Acquisition status": "Estado de la adquisición",
    "Rules": "Reglas",
    "Evaluated": "Evaluado",
    "Run": "Adquisición",
    "Parse": "Parsing",
    "Audit": "Auditoría",
    "Prices of accepted products": "Precios de libros aceptados",
    "Accepted products by category": "Libros aceptados por categoría",
    "Top 10 categories": "Diez categorías principales",
    "Browse all categories": "Ver todas las categorías",
    "Prices by category": "Precios por categoría",
    "Book": "Libro",
    "Cheapest book": "Libro más barato",
    "Most expensive book": "Libro más caro",
    "Price": "Precio",
    "All issues, including rejected and duplicate records": "Todos los problemas, incluidos los registros rechazados y duplicados",
    "First 20 rejected records in source order": "Primeros 20 registros rechazados en orden de origen",
    "Indicators from accepted records with valid field values": "Indicadores de registros aceptados con valores válidos",
    "Completeness across all audited records": "Completitud de todos los registros auditados",
    "Synthetic offline fixtures": "Datos sintéticos sin conexión",
    "name": "nombre",
    "category": "categoría",
    "price": "precio",
    "currency": "moneda",
    "description": "descripción",
    "image_url": "URL de imagen",
    "rating": "valoración",
    "availability": "disponibilidad",
    "stock": "existencias",
    "reviews": "reseñas",
    "acquired_at": "fecha de adquisición",
    "complete": "completo",
    "partial": "parcial",
    "catalog": "catálogo",
}


def render_html(audit, summary, samples, category_prices, extremes, *, lang="en"):
    def tr(value):
        return SPANISH.get(value, value) if lang == "es" else value

    counts = summary["counts"]
    total = counts["raw_lines"]
    labels = ("valid", "warning", "invalid", "duplicate")
    bars = []
    for index, label in enumerate(labels):
        width = 460 * counts[label] / total if total else 0
        y = 30 + index * 48
        bars.append(
            f'<text x="0" y="{y + 18}">{tr(label.title())}</text>'
            f'<rect class="{label}" x="115" y="{y}" width="{width:.2f}" height="26" rx="3"/>'
            f'<text x="590" y="{y + 18}">{counts[label]}</text>'
        )
    completeness = table(
        tr("Completeness across all audited records"),
        (tr("Field"), tr("Present"), tr("Total"), "%"),
        [
            (tr(field), value["present"], value["total"], value["pct"])
            for field, value in summary["completeness"].items()
        ],
    )
    business = summary["business"]
    prices = table(
        tr("Prices of accepted products"),
        tuple(map(tr, ("Currency", "Count", "Min", "Mean", "Max", "Sum"))),
        [
            (currency, group["count"], group["min"], group["mean"], group["max"], group["sum"])
            for currency, group in business["prices_by_currency"].items()
        ],
    )
    category_counts = business["categories"]
    category_names = sorted(category_counts, key=lambda name: (-category_counts[name], name))
    category_rows = [
        (name, category_counts[name], currency, group["min"], group["mean"], group["max"])
        for name in category_names
        for (category, currency), group in sorted(category_prices.items())
        if category == name
    ]
    category_headers = tuple(map(tr, ("Category", "Count", "Currency", "Min", "Mean", "Max")))
    top_category_rows = [row for row in category_rows if row[0] in category_names[:10]]
    top_categories = table(tr("Top 10 categories"), category_headers, top_category_rows)
    categories = table(
        tr("Prices by category"),
        category_headers,
        category_rows,
        table_id="category-prices",
        search_label=tr("Search categories"),
        lang=lang,
    )
    all_categories = (
        f"<details><summary>{escape(tr('Browse all categories'))}</summary>{categories}</details>"
    )
    book_rows = []
    for currency, (low, high) in sorted(extremes.items()):
        for title, row in (("Cheapest book", low), ("Most expensive book", high)):
            book_rows.append(
                "<tr><td>" + escape(tr(title)) + "</td><td>" + escape(currency) + "</td>"
                '<td><a href="'
                + escape(row["url"], quote=True)
                + '" rel="noopener noreferrer">'
                + escape(row["name"])
                + "</a></td><td>"
                + escape(row["category"])
                + "</td><td>"
                + escape(row["price"])
                + "</td></tr>"
            )
    books = (
        '<div class="table-wrap"><table><caption>'
        + escape(tr("Book"))
        + "</caption><thead><tr>"
        + "".join(
            f'<th scope="col">{escape(tr(h))}</th>'
            for h in ("Indicator", "Currency", "Book", "Category", "Price")
        )
        + "</tr></thead><tbody>"
        + ("".join(book_rows) or '<tr><td colspan="5">—</td></tr>')
        + "</tbody></table></div>"
    )
    issues = table(
        tr("All issues, including rejected and duplicate records"),
        (tr("Code"), tr("Count")),
        sorted(summary["issue_codes"].items(), key=lambda pair: (-pair[1], pair[0])),
    )
    examples = table(
        tr("First 20 rejected records in source order"),
        tuple(map(tr, ("Raw line", "Name", "Classification", "Representative"))),
        [
            (
                r["raw_line"],
                r["name"],
                tr(r["classification"].title()),
                r["representative_raw_line"],
            )
            for r in samples
        ],
    )
    indicators = table(
        tr("Indicators from accepted records with valid field values"),
        tuple(map(tr, ("Indicator", "Value", "Eligible count"))),
        [
            (tr("Mean rating"), business["mean_rating"], business["rated_count"]),
            (tr("Total stock"), business["total_stock"], business["stock_count"]),
            (tr("In stock (%)"), business["in_stock_pct"], sum(business["availability"].values())),
            (tr("Total reviews"), business["total_reviews"], business["reviews_count"]),
        ],
    )
    status = escape(tr(audit["status"]))
    scope = tr("Synthetic offline fixtures") if audit["synthetic"] else escape(tr(audit["scope"]))
    html = f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-CSP_HASH'">
<title>{tr("Catalog quality, with evidence.")} · {escape(audit["audit_id"])}</title>
<style>
:root{{color-scheme:light;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#18313e;background:#f2f5f7}}
*{{box-sizing:border-box}} body{{margin:0;line-height:1.55}} main{{max-width:1120px;margin:auto;padding:30px 24px 65px}}
header{{background:linear-gradient(135deg,#102b3a,#284b5a);color:#f5fafb;padding:44px max(24px,calc((100vw - 1072px)/2)) 48px}}
header a{{float:right;color:#d6f1eb;border:1px solid #71959c;border-radius:99px;padding:7px 16px;text-decoration:none;font-size:.86rem}}
h1{{font-size:clamp(2rem,4vw,3.5rem);line-height:1.1;letter-spacing:-.035em;margin:14px 0}} h2{{font-size:1.4rem;letter-spacing:-.02em;margin:0 0 10px}}
.eyebrow{{text-transform:uppercase;letter-spacing:.15em;color:#9bd4cb;font-size:.75rem;font-weight:700}}
section{{background:white;border:1px solid #dce5e9;border-radius:16px;padding:26px;margin:0 0 24px;box-shadow:0 7px 22px #102b3a0a}}
.intro,.note{{color:#4e6570;max-width:850px}} .notice{{border-left:4px solid #b88948;padding:13px 17px;background:#fbf7ee;border-radius:7px}}
.cards{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:24px 0}}
.card{{background:#f7fafb;border:1px solid #dce6e9;border-radius:12px;padding:18px;color:#516874;font-size:.84rem;font-weight:650}}
.card strong{{display:block;color:#18313e;font-size:1.95rem;letter-spacing:-.035em;margin-top:3px}}
.table-wrap{{overflow-x:auto;border:1px solid #dce5e9;border-radius:12px;margin:0}}
table{{border-collapse:collapse;width:100%;font-size:.9rem}} caption{{text-align:left;background:#f7f9fa;color:#465e69;font-weight:700;padding:13px 16px}}
th,td{{text-align:left;padding:10px 15px;border-top:1px solid #e5ebee;vertical-align:top;overflow-wrap:anywhere}}
th{{background:#f1f5f6;color:#4b626d;text-transform:uppercase;letter-spacing:.035em;font-size:.75rem;white-space:nowrap}}
tbody tr:nth-child(even){{background:#fafcfc}} tbody tr:hover{{background:#eef6f4}} td{{font-variant-numeric:tabular-nums}}
td a{{color:#126778;text-underline-offset:3px}} details{{margin-top:12px}} summary{{cursor:pointer;display:list-item;border:1px solid #b8d3cf;border-radius:10px;padding:12px 18px;color:#145c60;background:#f2faf7;font-weight:700}}
summary:hover{{background:#e8f5f1}} .badge{{font-size:.75rem;background:#dcefe8;border-radius:99px;padding:3px 8px}}
.table-controls{{display:flex;justify-content:space-between;align-items:end;gap:14px;margin:16px 0 10px}}
.table-controls label{{display:grid;gap:5px;color:#526773;font-size:.78rem;font-weight:700}}
.table-controls input,.table-controls select{{font:inherit;border:1px solid #cbd8dd;border-radius:9px;background:#fff;padding:9px 12px;color:#18313e;min-width:190px;outline:none}}
.table-controls input:focus,.table-controls select:focus{{border-color:#27877d;box-shadow:0 0 0 3px #27877d20}}
.pager{{display:flex;align-items:center;justify-content:flex-end;gap:8px;margin:8px 0 0;color:#526773;font-size:.84rem}}
.pager button{{border:1px solid #cbd8dd;border-radius:8px;padding:7px 12px;background:#fff;color:#245360;cursor:pointer;font:inherit}}
.pager button:hover:not(:disabled){{background:#edf6f4;border-color:#8ebbb3}}.pager button:disabled{{opacity:.45;cursor:default}}
.pager button.current{{background:#176b70;color:#fff;border-color:#176b70;box-shadow:0 2px 7px #176b7033}}
.pager .page-numbers{{display:flex;gap:5px}} .pager .page-status{{margin-right:auto;color:#60747e}}
tbody tr:nth-child(6n+1) td:first-child{{border-left:3px solid #3b8f82}} tbody tr:nth-child(6n+2) td:first-child{{border-left:3px solid #6f9fb0}}
tbody tr:nth-child(6n+3) td:first-child{{border-left:3px solid #c49a55}} tbody tr:nth-child(6n+4) td:first-child{{border-left:3px solid #8c83ac}}
tbody tr:nth-child(6n+5) td:first-child{{border-left:3px solid #5d9a75}} tbody tr:nth-child(6n) td:first-child{{border-left:3px solid #cb7e69}}
.table-block{{margin:16px 0 22px}}
svg{{width:100%;max-width:670px;height:auto}} svg text{{fill:#314b57;font-size:16px}}
.valid{{fill:#2d7b69}} .warning{{fill:#be8d42}} .invalid{{fill:#b95d61}} .duplicate{{fill:#70879c}}
code{{overflow-wrap:anywhere}} footer{{color:#536975;font-size:.87rem;margin:25px 0 6px}}
@media(max-width:700px){{.cards{{grid-template-columns:repeat(2,1fr)}} header a{{float:none;display:inline-block}} main{{padding:20px 14px}} section{{padding:19px}}}}
</style></head><body>
<header><a href="{"report.es.html" if lang == "en" else "report.html"}" hreflang="{"es" if lang == "en" else "en"}">{"Español" if lang == "en" else "English"}</a>
<p class="eyebrow">Scrapy Catalog Auditor · {scope}</p><h1>{tr("Catalog quality, with evidence.")}</h1></header>
<main><section><h2>{"Overview" if lang == "en" else "Resumen"}</h2>
<p class="intro">{"This report examines saved product pages from Books to Scrape. Parsing extracts book details; the audit validates them, classifies each record and computes the indicators below. Prices and ratings on this demonstration site have no real-world commercial meaning." if lang == "en" else "Este informe examina las páginas de productos guardadas de Books to Scrape. El parsing extrae los datos de los libros; la auditoría los valida, clasifica cada registro y calcula los indicadores siguientes. Los precios y las valoraciones de este sitio de demostración no tienen valor comercial real."}</p>
<div class="cards"><div class="card">{tr("Audited")}<strong>{total}</strong></div>
<div class="card">{tr("Accepted")}<strong>{counts["accepted"]}</strong></div>
<div class="card">{tr("Rejected")}<strong>{counts["rejected"]}</strong></div>
<div class="card">{tr("Acceptance")}<strong>{display(summary["acceptance_pct"])}{"%" if total else ""}</strong></div></div>
<p class="notice">{"Coverage is limited to the saved pages. An incomplete acquisition does not describe the entire catalog." if lang == "en" else "La cobertura se limita a las páginas guardadas. Una adquisición incompleta no describe todo el catálogo."}</p></section>
<section><h2>{tr("Quality classification")}</h2>
<p class="note">{"Each record belongs to exactly one class. Warnings can still be accepted; invalid and duplicate records are rejected." if lang == "en" else "Cada registro pertenece a una sola clase. Los registros con advertencias pueden aceptarse; los inválidos y duplicados se rechazan."}</p>
<svg viewBox="0 0 650 235" role="img" aria-labelledby="chart-title chart-desc">
<title id="chart-title">{tr("Quality classification")}</title>
<desc id="chart-desc">{"Counts are provided in the following table." if lang == "en" else "Las cantidades aparecen en la tabla siguiente."}</desc>
{"".join(bars)}</svg>
{table(tr("Classification totals"), (tr("Classification"), tr("Count")), [(tr(k.title()), counts[k]) for k in labels])}
{issues}</section><section><h2>{tr("Completeness")}</h2>
<p class="note">{"Presence is measured before business validation. Missing values remain null." if lang == "en" else "La presencia se mide antes de validar los datos. Los valores ausentes permanecen nulos."}</p>
{completeness}</section><section><h2>{tr("Prices of accepted products")}</h2>
<p class="note">{"Only accepted books with valid prices contribute. Currencies are kept separate." if lang == "en" else "Solo se incluyen libros aceptados con precios válidos. Las monedas se presentan por separado."}</p>
{prices}{books}</section><section><h2>{tr("Prices by category")}</h2>
<p class="note">{"The ten categories with the most accepted books appear first. Expand the full list to browse every category. Prices are calculated within each category and currency." if lang == "en" else "Primero aparecen las diez categorías con más libros aceptados. Despliega la lista completa para navegar por todas. Los precios se calculan dentro de cada categoría y moneda."}</p>
{top_categories}{all_categories}</section><section><h2>{tr("Other indicators")}</h2>{indicators}</section>
<section><h2>{tr("Rejected records")}</h2>{examples}</section>
<section><h2>{"Method and provenance" if lang == "en" else "Método y procedencia"}</h2>
<p class="note">{"Generated from finalized, hash-verified audit files. Regeneration does not rerun quality rules. N/A means no eligible value is available." if lang == "en" else "Generado a partir de archivos de auditoría finalizados y verificados por hash. Regenerarlo no vuelve a ejecutar las reglas de calidad. N/A indica que no hay un valor válido disponible."}</p>
<p>{tr("Audit")}: <code>{escape(audit["audit_id"])}</code><br>{tr("Run")}: <code>{escape(audit["run_id"])}</code><br>{tr("Parse")}: <code>{escape(audit["parse_id"])}</code></p>
<p>{tr("Audit status")}: <strong>{status}</strong> · {tr("Acquisition status")}: {escape(tr(audit["acquisition_status"]))}</p>
<footer>{tr("Rules")} {escape(audit["rules_version"])} · {tr("Evaluated")} {escape(audit["config"]["evaluated_at"])}</footer></section></main>
<script>
document.querySelectorAll('[data-search]').forEach(input => {{
  const table = document.getElementById(input.dataset.search);
  const body = table.tBodies[0];
  const rows = Array.from(body.rows);
  const pager = document.querySelector(`[data-pager="${{input.dataset.search}}"]`);
  const size = document.querySelector(`[data-size="${{input.dataset.search}}"]`);
  const labels = {json.dumps({"previous": "Previous", "next": "Next", "page": "Page", "of": "of"} if lang == "en" else {"previous": "Anterior", "next": "Siguiente", "page": "Página", "of": "de"}, ensure_ascii=False)};
  let page = 0;
  function render() {{
    const query = input.value.trim().toLocaleLowerCase();
    const matched = rows.filter(row => row.textContent.toLocaleLowerCase().includes(query));
    const perPage = Number(size.value);
    const pages = Math.max(1, Math.ceil(matched.length / perPage));
    page = Math.min(page, pages - 1);
    rows.forEach(row => {{ row.hidden = true; }});
    matched.slice(page * perPage, (page + 1) * perPage).forEach(row => {{ row.hidden = false; }});
    pager.replaceChildren();
    const previous = document.createElement('button');
    previous.textContent = labels.previous; previous.disabled = page === 0;
    previous.addEventListener('click', () => {{ page--; render(); }});
    const pageNumbers = document.createElement('span');
    pageNumbers.className = 'page-numbers';
    for (let index = 0; index < pages; index++) {{
      const button = document.createElement('button');
      button.textContent = String(index + 1);
      button.classList.toggle('current', index === page);
      button.setAttribute('aria-current', index === page ? 'page' : 'false');
      button.addEventListener('click', () => {{ page = index; render(); }});
      pageNumbers.append(button);
    }}
    const next = document.createElement('button');
    next.textContent = labels.next; next.disabled = page >= pages - 1;
    next.addEventListener('click', () => {{ page++; render(); }});
    const status = document.createElement('span');
    status.className = 'page-status';
    status.textContent = `${{labels.page}} ${{page + 1}} ${{labels.of}} ${{pages}} · ${{matched.length}}`;
    pager.append(status, previous, pageNumbers, next);
  }}
  input.addEventListener('input', () => {{ page = 0; render(); }});
  size.addEventListener('change', () => {{ page = 0; render(); }});
  render();
}});
</script>
</body></html>"""
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    script_hash = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    return html.replace("CSP_HASH", script_hash)


def generate_report(data_dir, reports_dir, audit_id):
    source = stage_path(data_dir, "audits", audit_id)
    audit = read_json(safe_path(source, "audit.json"))
    if audit["audit_id"] != audit_id or audit["status"] not in {"complete", "partial"}:
        raise ArtifactError("Audit is not finalized")
    verify_outputs(source, audit)
    summary = read_json(safe_path(source, "summary.json"))
    category_prices, extremes = book_prices(source)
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
            render_html(audit, summary, samples, category_prices, extremes).encode("utf-8"),
        )
        atomic_bytes(
            safe_path(destination, "report.es.html"),
            render_html(audit, summary, samples, category_prices, extremes, lang="es").encode(
                "utf-8"
            ),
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
        spanish_lines = [
            "# Auditoría del catálogo",
            "",
            "Este informe resume la calidad de los datos extraídos de las páginas guardadas de Books to Scrape.",
            "",
            f"Auditoría: `{audit_id}`",
            "",
            f"Estado: {audit['status']}",
            f"Estado de la adquisición: {audit['acquisition_status']}",
            "",
            "| Clasificación | Cantidad |",
            "| --- | ---: |",
            *[
                f"| {SPANISH[k.title()]} | {summary['counts'][k]} |"
                for k in ("valid", "warning", "invalid", "duplicate")
            ],
            "",
            f"Aceptación: {display(summary['acceptance_pct'])}%"
            if summary["counts"]["raw_lines"]
            else "Aceptación: N/A",
            "",
            "La cobertura se limita a los documentos guardados. Consulte report.es.html para todos los indicadores.",
        ]
        atomic_bytes(
            safe_path(destination, "report.es.md"),
            ("\n".join(spanish_lines) + "\n").encode("utf-8"),
        )
        receipt.update(
            status="complete",
            outputs=output_hashes(
                destination, ("report.html", "report.es.html", "report.md", "report.es.md")
            ),
        )
    except BaseException as exc:
        receipt.update(status="failed", error=str(exc))
        raise
    finally:
        write_json(safe_path(destination, "report.json"), receipt, replace=True)
    return {
        **receipt,
        "path": str(destination / "report.html"),
        "path_es": str(destination / "report.es.html"),
    }
