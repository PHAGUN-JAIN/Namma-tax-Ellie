"""Build the site's JSON aggregates from the cleaned DuckDB views."""
import json
from datetime import datetime, timezone

import db


def rows(con, sql: str, params=None) -> list[dict]:
    rel = con.execute(sql, params or [])
    cols = [d[0] for d in rel.description]
    out = []
    for r in rel.fetchall():
        d = {}
        for k, v in zip(cols, r):
            if hasattr(v, "isoformat"):
                v = v.isoformat()
            elif isinstance(v, float):
                v = round(v, 2)
            d[k] = v
        out.append(d)
    return out


def write(name: str, data) -> None:
    db.SITE_DATA.mkdir(parents=True, exist_ok=True)
    path = db.SITE_DATA / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"build: wrote {path.relative_to(db.ROOT.parent)}")


def build(con) -> dict:
    summary = rows(con, """
        SELECT count(*) AS payments, sum(gross_amount) AS paid_gross, sum(net_amount) AS paid_net,
               sum(gross_amount) FILTER (WHERE is_citywide) AS citywide_paid,
               max(date) AS data_through, count(DISTINCT head_code) AS heads,
               count(DISTINCT ward_key) AS wards
        FROM pay
    """)[0]
    b = rows(con, """
        WITH mapped AS (
            SELECT DISTINCT budget_head_code FROM read_csv(
                '{REF_CSV}', header=true, all_varchar=true)
        ),
        budget_dedup AS (
            SELECT budget_head_code,
                   sum(TRY_CAST(budget_estimate AS DOUBLE)) AS budgeted
            FROM read_csv('{REF_CSV}', header=true, all_varchar=true)
            GROUP BY 1
        )
        SELECT count(DISTINCT b.budget_head_code) AS heads_with_budget,
               sum(b.budgeted) AS budgeted,
               sum(p.paid) AS paid_against_budgeted_heads
        FROM budget_dedup b
        LEFT JOIN (
            SELECT cx.budget_head_code, sum(py.gross_amount) AS paid
            FROM read_csv('{CX_CSV}', header=true, all_varchar=true) cx
            JOIN pay py ON cx.payment_head_code = py.head_code
            GROUP BY 1
        ) p ON b.budget_head_code = p.budget_head_code
    """.replace('{REF_CSV}', str(db.REF / 'budget.csv'))
       .replace('{CX_CSV}', str(db.REF / 'head_crosswalk.csv')))[0]
    summary.update(b)
    summary.update(
        fy=db.FY_LABEL,
        fy_start=db.FY_START,
        citywide_share=round(summary["citywide_paid"] / summary["paid_gross"], 4),
        built_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        sources={"payments": db.PAYMENTS_DATASET, "tenders": db.TENDERS_DATASET,
                 "portal": db.WORKS_BILL_PORTAL, "civictrace": db.CIVICTRACE},
    )

    heads = rows(con, """
        SELECT p.head_code AS code, any_value(p.head_name) AS name, mode(p.department) AS department,
               count(*) AS payments, sum(p.gross_amount) AS paid,
               any_value(b.budgeted) AS budgeted,
               any_value(b.source) AS budget_source,
               any_value(b.confidence) AS budget_confidence
        FROM pay p LEFT JOIN budget b USING (head_code)
        GROUP BY 1 ORDER BY paid DESC
    """)
    monthly = rows(con, """
        SELECT head_code AS code, strftime(month_start, '%Y-%m') AS m, sum(gross_amount) AS paid
        FROM pay GROUP BY 1, 2 ORDER BY 1, 2
    """)
    by_code: dict[str, list] = {}
    for r in monthly:
        by_code.setdefault(r["code"], []).append({"m": r["m"], "paid": r["paid"]})
    for h in heads:
        h["monthly"] = by_code.get(h["code"], [])
        h["utilisation"] = round(h["paid"] / h["budgeted"], 4) if h["budgeted"] else None

    departments = rows(con, """
        SELECT department, count(*) AS payments, sum(gross_amount) AS paid,
               count(DISTINCT head_code) AS heads
        FROM pay GROUP BY 1 ORDER BY paid DESC
    """)
    dept_monthly = rows(con, """
        SELECT department, strftime(month_start, '%Y-%m') AS m, sum(gross_amount) AS paid
        FROM pay GROUP BY 1, 2 ORDER BY 1, 2
    """)
    for d in departments:
        dh = [h for h in heads if h["department"] == d["department"]]
        budgeted = sum(h["budgeted"] or 0 for h in dh)
        d["budgeted"] = budgeted or None
        d["top_heads"] = [{"code": h["code"], "name": h["name"], "paid": h["paid"]} for h in dh[:8]]
        d["monthly"] = [{"m": r["m"], "paid": r["paid"]} for r in dept_monthly if r["department"] == d["department"]]

    wards = rows(con, """
        SELECT ward_key AS key, any_value(ward_scheme) AS scheme, any_value(ward_number) AS number,
               any_value(ward_name) AS name, mode(office_area) AS office_area,
               count(*) AS payments, sum(gross_amount) AS paid,
               count(DISTINCT contractor_name) AS contractors
        FROM pay WHERE NOT is_citywide GROUP BY 1 ORDER BY paid DESC
    """)
    ward_dept = rows(con, """
        SELECT ward_key AS key, department, sum(gross_amount) AS paid
        FROM pay WHERE NOT is_citywide GROUP BY 1, 2 ORDER BY 3 DESC
    """)
    ward_works = rows(con, """
        SELECT ward_key AS key, work_bill_id AS bill_id, date, left(work_description, 160) AS work,
               contractor_name AS contractor, gross_amount AS paid, head_code, bill_type
        FROM pay WHERE NOT is_citywide
        QUALIFY row_number() OVER (PARTITION BY ward_key ORDER BY gross_amount DESC) <= 5
    """)
    wd, ww = {}, {}
    for r in ward_dept:
        wd.setdefault(r.pop("key"), []).append(r)
    for r in ward_works:
        ww.setdefault(r.pop("key"), []).append(r)
    for w in wards:
        w["by_department"] = wd.get(w["key"], [])
        w["top_works"] = ww.get(w["key"], [])

    citywide = rows(con, """
        SELECT ward_name AS unit, mode(department) AS department, count(*) AS payments,
               sum(gross_amount) AS paid
        FROM pay WHERE is_citywide GROUP BY 1 ORDER BY paid DESC
    """)
    offices = rows(con, """
        SELECT office_area, count(*) AS payments, sum(gross_amount) AS paid
        FROM pay GROUP BY 1 ORDER BY paid DESC
    """)
    tenders = rows(con, f"""
        SELECT corporation, category, count(*) AS tenders,
               sum(coalesce(estimated_value, tender_value)) AS estimated
        FROM tenders WHERE published_at >= TIMESTAMP '{db.FY_START}'
        GROUP BY 1, 2 ORDER BY 1, tenders DESC
    """)

    write("summary.json", summary)
    write("departments.json", departments)
    write("heads.json", heads)
    write("wards.json", wards)
    write("citywide.json", citywide)
    write("offices.json", offices)
    write("tenders.json", tenders)
    return summary


if __name__ == "__main__":
    s = build(db.connect())
    print(f"build: {s['payments']} payments, ₹{s['paid_gross']/1e7:,.1f} crore gross")
