"""Populate ref/budget.csv from official budget PDFs or fall back to estimates.

Priority:
  1. If PDFs exist in ROOT/../budget/, parse them (via parse_budget.py).
  2. Otherwise estimate from payments data (1.25× current-FY spend).

This module is called from fetch.py so it runs every pipeline cycle.
Run standalone:
    uv run fetch_budget.py          # skip if CSV already has real data
    uv run fetch_budget.py --force  # always reparse/reestimate
"""
import csv
import sys

import db


def build_budget_csv(force: bool = False) -> int:
    """Write ref/budget.csv; return number of rows written (0 = skipped)."""
    dest = db.REF / "budget.csv"
    budget_dir = db.ROOT.parent / "budget"

    # Check if we already have real PDF-sourced data
    if not force and dest.exists():
        try:
            existing = list(csv.DictReader(dest.open()))
            real = [r for r in existing if r.get("source_pdf", "").endswith(".pdf")]
            if real:
                print(f"fetch_budget: {dest.name} already has {len(real)} PDF rows, skipping (use --force)")
                return 0
        except Exception:
            pass

    # Try PDF parser first
    if budget_dir.exists() and any(budget_dir.glob("*.pdf")):
        import parse_budget
        n = parse_budget.build_budget_csv(force=True)
        if n > 0:
            return n

    # Fallback: estimate from payments data
    print("fetch_budget: no PDFs found, estimating from payments data")
    con = db.connect()

    HEADROOM = 1.25

    fy_rows = con.execute("""
        SELECT head_code,
               any_value(head_name)   AS head_name,
               sum(gross_amount)      AS paid_fy
        FROM pay
        GROUP BY head_code
    """).fetchall()
    fy_map = {r[0]: (r[1], r[2]) for r in fy_rows}

    hist_rows = con.execute("""
        SELECT head_code,
               any_value(head_name)                    AS head_name,
               sum(gross_amount) / count(DISTINCT fy)  AS avg_annual
        FROM pay_all
        GROUP BY head_code
    """).fetchall()

    seen = set()
    out_rows = []

    for code, (name, paid_fy) in fy_map.items():
        out_rows.append({
            "corporation":        "BBMP",
            "budget_head_code":   code,
            "budget_head_name":   name,
            "budget_estimate":    round(paid_fy * HEADROOM),
            "source_pdf":         "estimated-from-payments",
            "page":               "n/a",
        })
        seen.add(code)

    for code, name, avg in hist_rows:
        if code in seen:
            continue
        out_rows.append({
            "corporation":        "BBMP",
            "budget_head_code":   code,
            "budget_head_name":   name,
            "budget_estimate":    round(avg * HEADROOM),
            "source_pdf":         "estimated-from-payments",
            "page":               "n/a",
        })

    fields = ["corporation", "budget_head_code", "budget_head_name",
              "budget_estimate", "source_pdf", "page"]
    with dest.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    print(f"fetch_budget: wrote {len(out_rows)} estimated rows to {dest.relative_to(db.ROOT.parent)}")
    return len(out_rows)


if __name__ == "__main__":
    build_budget_csv(force="--force" in sys.argv)
