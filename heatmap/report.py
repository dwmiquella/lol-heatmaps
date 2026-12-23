"""Self-contained HTML report: no scripts, no external files, safe to share or print."""

import base64
import re
from html import escape

STYLE = """
body{font:16px/1.5 system-ui,sans-serif;color:#172235;background:#f3f6fb;margin:0}
main{max-width:1100px;margin:auto;padding:32px 20px}
section{background:#fff;border:1px solid #dbe3ef;border-radius:10px;padding:20px;margin:16px 0}
h1{margin:0}h2{font-size:1.1rem;margin:0 0 10px}img{width:100%}
.muted{color:#526078;font-size:.9rem}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:6px 10px;border-bottom:1px solid #e6ebf3}
th:first-child,td:first-child{text-align:left}
"""


def _bold(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escape(text))


def _cell(value) -> str:
    return escape(f"{value:,.2f}" if isinstance(value, float) else str(value))


def build_report(
    title: str,
    subtitle: str,
    chart_png: bytes,
    insights: list[str],
    columns: list[str],
    rows: list[list],
    notes: list[str],
) -> str:
    """Combine one figure, takeaways and a table. All text is escaped."""
    image = base64.b64encode(chart_png).decode()
    head = "".join(f"<th>{escape(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td>{_cell(v)}</td>" for v in row) + "</tr>" for row in rows)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{escape(title)}</title><style>{STYLE}</style></head><body><main>
<h1>{escape(title)}</h1><p class="muted">{escape(subtitle)}</p>
<section><h2>Key takeaways</h2><ul>{"".join(f"<li>{_bold(i)}</li>" for i in insights)}</ul></section>
<section><h2>Maps</h2><img alt="Heatmaps and difference map" src="data:image/png;base64,{image}"></section>
<section><h2>Full-game statistics</h2><table><tr>{head}</tr>{body}</table></section>
<p class="muted">{"<br>".join(escape(n) for n in notes)}</p>
<p class="muted">Made with LoL Heatmaps, an unofficial fan project. Not endorsed by Riot Games.</p>
</main></body></html>"""
