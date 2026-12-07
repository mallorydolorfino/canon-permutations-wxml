import html
import json
import math
import os
import sys

CHECKPOINT_FILE = "results_checkpoint.json"
TEX_FILE = "results_table.tex"
HTML_FILE = "results_report.html"

LATEX_MAP = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def latex_escape(text):
    return "".join(LATEX_MAP.get(ch, ch) for ch in str(text))


def extract_records(checkpoint):
    """Flattens results_checkpoint.json into uniform sequence records."""
    records = []

    for label, entry in checkpoint.items():
        grid = entry.get("grid", {})
        has_oeis = any(
            entry.get(key)
            for key in ("oeis_fixed_n", "oeis_fixed_k", "oeis_fixed_k_div_nfact")
        )

        if has_oeis:
            axes = [
                ("fixed_n", "oeis_fixed_n"),
                ("fixed_k", "oeis_fixed_k"),
                ("fixed_k_div_n!", "oeis_fixed_k_div_nfact"),
            ]
            for axis_name, dict_key in axes:
                block = entry.get(dict_key, {})
                for p_str, info in sorted(block.items(), key=lambda kv: int(kv[0])):
                    seq = info.get("sequence", [])
                    oeis = info.get("oeis", {})
                    ids = oeis.get("ids", [])
                    records.append({
                        "pattern_set": label,
                        "axis": axis_name,
                        "param": int(p_str),
                        "sequence": seq,
                        "status": oeis.get("status", "unknown"),
                        "ids": ids,
                        "total_matches": oeis.get("total_matches", len(ids)),
                        "name": oeis.get("name", ""),
                        "note": oeis.get("note", ""),
                    })
        else:
            # Fallback if the run used --skip-oeis
            max_n = max((int(x) for x in grid.keys()), default=0)
            max_k = max((int(k) for row in grid.values() for k in row.keys()), default=0)

            for n in range(1, max_n + 1):
                row = grid.get(str(n), {})
                seq = []
                for k in range(1, max_k + 1):
                    if str(k) not in row or row[str(k)] is None:
                        break
                    seq.append(row[str(k)])
                if seq:
                    records.append({
                        "pattern_set": label,
                        "axis": "fixed_n",
                        "param": n,
                        "sequence": seq,
                        "status": "not_checked",
                        "ids": [],
                        "total_matches": 0,
                        "name": "",
                        "note": "Run oeis_runner.py --oeis-only to query OEIS",
                    })

            for k in range(1, max_k + 1):
                seq = []
                for n in range(1, max_n + 1):
                    row = grid.get(str(n), {})
                    if str(k) not in row or row[str(k)] is None:
                        break
                    seq.append(row[str(k)])
                if seq:
                    records.append({
                        "pattern_set": label,
                        "axis": "fixed_k",
                        "param": k,
                        "sequence": seq,
                        "status": "not_checked",
                        "ids": [],
                        "total_matches": 0,
                        "name": "",
                        "note": "Run oeis_runner.py --oeis-only to query OEIS",
                    })
                    if len(seq) >= 3 and any(v > 0 for v in seq) and all(
                        v % math.factorial(i + 1) == 0 for i, v in enumerate(seq)
                    ):
                        reduced = [v // math.factorial(i + 1) for i, v in enumerate(seq)]
                        records.append({
                            "pattern_set": label,
                            "axis": "fixed_k_div_n!",
                            "param": k,
                            "sequence": reduced,
                            "status": "not_checked",
                            "ids": [],
                            "total_matches": 0,
                            "name": "",
                            "note": "Run oeis_runner.py --oeis-only to query OEIS",
                        })

    return records


def format_oeis_latex(r):
    ids = r["ids"]
    if not ids:
        return latex_escape(r["status"].replace("_", " "))
    shown = ids[:3]
    links = []
    for oid in shown:
        if oid.startswith("A") and oid[1:].isdigit():
            links.append(rf"\href{{https://oeis.org/{oid}}}{{{oid}}}")
        else:
            links.append(latex_escape(oid))
    out = ", ".join(links)
    if r["total_matches"] > len(shown):
        out += rf" (+{r['total_matches'] - len(shown)} more)"
    return out


def export_latex(records):
    filtered = [r for r in records if len(r["sequence"]) >= 3]
    if not filtered:
        filtered = records

    axis_labels = {
        "fixed_n": lambda p: f"$n={p}$",
        "fixed_k": lambda p: f"$k={p}$",
        "fixed_k_div_n!": lambda p: f"$k={p}$ ($\\div n!$)",
    }

    lines = [
        r"\documentclass[10pt, landscape]{article}",
        r"\usepackage[margin=0.6in]{geometry}",
        r"\usepackage{booktabs}",
        r"\usepackage{longtable}",
        r"\usepackage[colorlinks=true, urlcolor=blue]{hyperref}",
        r"",
        r"\begin{document}",
        r"",
        r"% --- BEGIN TABLE (copy this block into your own paper or slides) ---",
        r"\begin{longtable}{llllp{6cm}}",
        r"\caption{Canon permutation avoidance sequences and OEIS classifications.} \\",
        r"\toprule",
        r"Pattern Set $\Lambda$ & Slice & Sequence (first terms) & OEIS / Local ID & Notes \\",
        r"\midrule",
        r"\endfirsthead",
        r"\toprule",
        r"Pattern Set $\Lambda$ & Slice & Sequence (first terms) & OEIS / Local ID & Notes \\",
        r"\midrule",
        r"\endhead",
        r"\bottomrule",
        r"\endfoot",
    ]

    for r in filtered:
        pat = latex_escape(r["pattern_set"])
        slice_str = axis_labels.get(r["axis"], lambda p: str(p))(r["param"])
        seq_str = ", ".join(str(x) for x in r["sequence"][:8])
        if len(r["sequence"]) > 8:
            seq_str += r", \dots"
        oid_str = format_oeis_latex(r)
        desc = r["name"] if r["name"] else r["status"].replace("_", " ")
        if len(desc) > 85:
            desc = desc[:82] + "..."
        desc_str = latex_escape(desc)
        lines.append(f"{pat} & {slice_str} & {seq_str} & {oid_str} & {desc_str} \\\\")

    lines.extend([
        r"\end{longtable}",
        r"% --- END TABLE ---",
        r"",
        r"\end{document}",
    ])

    with open(TEX_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def format_oeis_html(r):
    ids = r["ids"]
    if not ids:
        return f"<span class='muted'>{html.escape(r['status'].replace('_', ' '))}</span>"
    parts = []
    for oid in ids[:5]:
        esc = html.escape(oid)
        if oid.startswith("A") and oid[1:].isdigit():
            parts.append(f"<a href='https://oeis.org/{esc}' target='_blank' rel='noopener'>{esc}</a>")
        else:
            parts.append(f"<strong>{esc}</strong>")
    out = ", ".join(parts)
    if r["total_matches"] > 5:
        out += f" <span class='muted'>(+{r['total_matches'] - 5} more)</span>"
    return out


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Canon Permutation Avoidance Report</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; margin: 2rem; color: #1f2937; background: #f9fafb; }
  h1, h2 { margin-bottom: 0.4rem; }
  .summary { display: flex; gap: 1rem; flex-wrap: wrap; margin: 1rem 0 1.25rem; }
  .stat { background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 0.75rem 1rem; min-width: 150px; }
  .stat-val { font-size: 1.4rem; font-weight: 700; color: #111827; }
  .stat-lbl { font-size: 0.8rem; color: #6b7280; }
  .controls { display: flex; gap: 0.75rem; flex-wrap: wrap; margin: 1rem 0; }
  input, select { padding: 0.5rem 0.75rem; border: 1px solid #d1d5db; border-radius: 6px; font-size: 0.95rem; background: #fff; }
  input { min-width: 280px; }
  table { width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden; }
  th, td { padding: 0.6rem 0.75rem; border-bottom: 1px solid #e5e7eb; text-align: left; font-size: 0.9rem; vertical-align: top; }
  th { background: #f3f4f6; font-weight: 600; }
  .seq { font-family: ui-monospace, SFMono-Regular, monospace; font-size: 0.85rem; }
  .badge { color: #fff; padding: 0.2rem 0.55rem; border-radius: 999px; font-size: 0.75rem; white-space: nowrap; }
  .muted { color: #6b7280; font-size: 0.85rem; }
  details { background: #fff; border: 1px solid #e5e7eb; padding: 0.75rem 1rem; margin: 0.5rem 0; border-radius: 8px; }
  summary { cursor: pointer; font-weight: 600; }
  .grid-wrap { overflow-x: auto; margin-top: 0.75rem; }
  .grid-table { width: auto; }
  .grid-table td, .grid-table th { text-align: right; font-family: ui-monospace, monospace; }
</style>
</head>
<body>
  <h1>Canon Permutation Avoidance Report</h1>
  <p class="muted">Generated from <code>__CHECKPOINT_FILE__</code></p>

  <div class="summary">
    <div class="stat"><div class="stat-val">__NUM_SETS__</div><div class="stat-lbl">Pattern Sets</div></div>
    <div class="stat"><div class="stat-val">__NUM_RECORDS__</div><div class="stat-lbl">Sequence Slices</div></div>
    <div class="stat"><div class="stat-val" style="color:#16a34a;">__NUM_UNIQUE__</div><div class="stat-lbl">Unique OEIS Matches</div></div>
    <div class="stat"><div class="stat-val" style="color:#d97706;">__NUM_NEW__</div><div class="stat-lbl">New (Not in OEIS)</div></div>
  </div>

  <div class="controls">
    <input id="search" type="text" placeholder="Filter by pattern, sequence, A-number, or note...">
    <select id="statusFilter">
      <option value="all">All OEIS Statuses</option>
      <option value="unique_match">Unique OEIS Match</option>
      <option value="new_local_entry">New (Not in OEIS)</option>
      <option value="multiple_matches">Multiple Matches</option>
      <option value="too_short">Too Short (&lt;3 terms)</option>
      <option value="not_checked">Not Checked</option>
    </select>
    <select id="axisFilter">
      <option value="all">All Slices</option>
      <option value="fixed_n">Fixed n (varying k)</option>
      <option value="fixed_k">Fixed k (varying n)</option>
      <option value="fixed_k_div_n!">Fixed k &divide; n! (lattice words)</option>
    </select>
  </div>

  <table id="seqTable">
    <thead>
      <tr>
        <th>Pattern Set</th>
        <th>Slice</th>
        <th>Sequence</th>
        <th>Status</th>
        <th>OEIS / Local ID</th>
        <th>Description / Note</th>
      </tr>
    </thead>
    <tbody>
      __ROWS_HTML__
    </tbody>
  </table>

  <h2 style="margin-top:2rem;">Full (n, k) Count Grids</h2>
  __GRIDS_HTML__

<script>
  const search = document.getElementById("search");
  const statusFilter = document.getElementById("statusFilter");
  const axisFilter = document.getElementById("axisFilter");
  const rows = Array.from(document.querySelectorAll("#seqTable tbody tr"));

  function applyFilters() {
    const q = search.value.toLowerCase();
    const st = statusFilter.value;
    const ax = axisFilter.value;
    for (const row of rows) {
      const matchText = row.textContent.toLowerCase().includes(q);
      const matchStatus = (st === "all" || row.dataset.status === st);
      const matchAxis = (ax === "all" || row.dataset.axis === ax);
      row.style.display = (matchText && matchStatus && matchAxis) ? "" : "none";
    }
  }
  search.addEventListener("input", applyFilters);
  statusFilter.addEventListener("change", applyFilters);
  axisFilter.addEventListener("change", applyFilters);
</script>
</body>
</html>
"""


def export_html(checkpoint, records):
    badge_colors = {
        "unique_match": "#16a34a",
        "new_local_entry": "#d97706",
        "multiple_matches": "#2563eb",
        "too_short": "#6b7280",
        "not_checked": "#6b7280",
        "error": "#dc2626",
    }

    rows_html = []
    for r in records:
        color = badge_colors.get(r["status"], "#6b7280")
        seq_str = ", ".join(str(x) for x in r["sequence"])
        desc = html.escape(r["name"] or r["note"] or "")
        rows_html.append(
            f"<tr data-status='{html.escape(r['status'])}' data-axis='{html.escape(r['axis'])}'>"
            f"<td><code>{html.escape(r['pattern_set'])}</code></td>"
            f"<td>{html.escape(r['axis'])} = {r['param']}</td>"
            f"<td class='seq'>{html.escape(seq_str)}</td>"
            f"<td><span class='badge' style='background:{color}'>{html.escape(r['status'])}</span></td>"
            f"<td>{format_oeis_html(r)}</td>"
            f"<td>{desc}</td>"
            f"</tr>"
        )

    grids_html = []
    for label, entry in checkpoint.items():
        grid = entry.get("grid", {})
        if not grid:
            continue
        ns = sorted(int(x) for x in grid.keys())
        ks = sorted({int(k) for row in grid.values() for k in row.keys()})
        header = "".join(f"<th>k={k}</th>" for k in ks)
        body = []
        for n in ns:
            row = grid.get(str(n), {})
            cells = "".join(f"<td>{row.get(str(k), '—')}</td>" for k in ks)
            body.append(f"<tr><th>n={n}</th>{cells}</tr>")
        grids_html.append(
            f"<details><summary><code>{html.escape(label)}</code> "
            f"<span class='muted'>({len(ns)} rows &times; up to {len(ks)} cols)</span></summary>"
            f"<div class='grid-wrap'><table class='grid-table'><thead><tr><th>n \\ k</th>{header}</tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table></div></details>"
        )

    num_unique = sum(1 for r in records if r["status"] == "unique_match")
    num_new = sum(1 for r in records if r["status"] == "new_local_entry")

    page = (
        HTML_TEMPLATE
        .replace("__CHECKPOINT_FILE__", html.escape(CHECKPOINT_FILE))
        .replace("__NUM_SETS__", str(len(checkpoint)))
        .replace("__NUM_RECORDS__", str(len(records)))
        .replace("__NUM_UNIQUE__", str(num_unique))
        .replace("__NUM_NEW__", str(num_new))
        .replace("__ROWS_HTML__", "\n      ".join(rows_html))
        .replace("__GRIDS_HTML__", "\n  ".join(grids_html))
    )

    with open(HTML_FILE, "w", encoding="utf-8") as f:
        f.write(page)


def main():
    if not os.path.exists(CHECKPOINT_FILE):
        print(f"Error: {CHECKPOINT_FILE} not found in this folder.")
        sys.exit(1)

    with open(CHECKPOINT_FILE, "r", encoding="utf-8") as f:
        checkpoint = json.load(f)

    records = extract_records(checkpoint)
    export_latex(records)
    export_html(checkpoint, records)

    print("Export complete! Created:")
    print(f"  - {TEX_FILE}   (standalone Overleaf-ready LaTeX document)")
    print(f"  - {HTML_FILE}  (double-click to open in your browser)")


if __name__ == "__main__":
    main()