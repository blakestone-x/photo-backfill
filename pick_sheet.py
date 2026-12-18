"""Render a static paper worksheet for Photo Backfill's existing plan."""

from html import escape


CSS = """*{box-sizing:border-box}
body{margin:0;background:#f4efe5;color:#172b2d;font:16px/1.5 system-ui,sans-serif}
main{max-width:780px;margin:24px auto;padding:24px;background:#fffdf7}
header{border-top:6px solid #36706a;padding-top:15px}
h1,h2,p{margin:0}
h1{font:700 2.25rem/1.1 Georgia,serif;margin:.25em 0 .4em}
h2{font-size:1.12rem;margin-bottom:.4em}
.eyebrow{font-size:.72rem;letter-spacing:.16em;text-transform:uppercase;font-weight:800}
.result{border:1px solid #36706a;padding:.6em .8em;margin:1em 0;color:#183b38}
.result.partial{border-color:#a65a19;color:#682f06}
section{margin-top:1.2em}
section p{margin-bottom:.5em}
table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:.87rem}
td,th{padding:.45em .33em;border-bottom:1px solid #b5c4bd;text-align:left;
      overflow-wrap:anywhere;vertical-align:top}
thead th{background:#e6eee7}
.picks th:nth-child(1){width:22%}
.picks th:nth-child(3){width:16%;text-align:center}
.picks th:nth-child(4){width:23%;text-align:center}
.picks td:nth-last-child(-n+2){text-align:center}
.projected th:first-child{width:36%}
small{display:block;font-weight:400}
.tick{display:inline-block;border:1px solid #172b2d;width:1.1em;height:1.1em}
footer{margin-top:1em;border-top:1px solid #b5c4bd;padding:.5em 0;font-size:.8rem}
@media(max-width:520px){main{margin:0;padding:16px}h1{font-size:1.85rem}}
@media print{
 body,main{background:white;color:black}main{max-width:none;margin:0;padding:0;font-size:11pt}
 h1{font-size:26pt}h2{break-after:avoid}tr{break-inside:avoid}
 thead{display:table-header-group}table{font-size:10pt}
}"""


def render(report, selection, budget, gap, unknown, held):
    short_before = {row.group for row in report if row.confirmed < row.target}
    status = "Targets still short" if gap else "Targets met if completed"
    banner_class = "result partial" if gap else "result"
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>Photo Backfill | Photography pick list</title>',
        f'<style>{CSS}</style></head><body><main>',
        '<header><p class="eyebrow">Photo Backfill / Paper worksheet</p>',
        '<h1>Photography pick list</h1>',
        '<p>Mark photos taken and accepted on paper. This plan does not assign work '
        'or update your catalog.</p></header>',
        f'<div class="{banner_class}"><strong>{status}</strong><br>'
        f'{len(selection)} of {budget} object slots proposed.</div>',
        '<section><h2>Suggested objects</h2>',
    ]
    if selection:
        parts.append('<table class="picks"><thead><tr><th scope="col">Object</th>'
                     '<th scope="col">Groups short before this plan</th>'
                     '<th scope="col">Taken</th><th scope="col">Accepted</th></tr></thead><tbody>')
        for row in selection:
            groups = escape(", ".join(sorted(set(row.groups) & short_before)))
            parts.append(f'<tr><th scope="row">{escape(row.id)}</th><td>{groups}</td>'
                         '<td><span class="tick" aria-hidden="true"></span></td>'
                         '<td><span class="tick" aria-hidden="true"></span></td></tr>')
        parts.append('</tbody></table>')
    else:
        parts.append('<p>No helpful objects selected.</p>')
    parts.extend([
        '</section><section><h2>Coverage if photos are accepted</h2>',
        '<p>Projected counts are not confirmed photographs.</p>',
        '<table class="projected"><thead><tr><th scope="col">Group</th>'
        '<th scope="col">Now</th><th scope="col">If done</th><th scope="col">Target</th>'
        '<th scope="col">Short</th></tr></thead><tbody>',
    ])
    for row in report:
        detail = []
        if row.unknown:
            detail.append(f"{row.unknown} unknown")
        if row.unreachable:
            detail.append(f"{row.unreachable} out of reach with available objects")
        note = f'<small>{"; ".join(detail)}</small>' if detail else ""
        parts.append(f'<tr><th scope="row">{escape(row.group)}{note}</th><td>{row.confirmed}</td>'
                     f'<td>{row.projected}</td><td>{row.target}</td><td>{row.short}</td></tr>')
    parts.append(f'</tbody></table></section><footer>{unknown} unknown and {held} known missing '
                 'but held are not candidates or confirmed evidence. Verify photos and update '
                 'the source catalog separately.</footer></main></body></html>')
    return "\n".join(parts)
