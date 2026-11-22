"""Rule-based signals for the Scan step. Each signal is a candidate issue, not a finding."""
import hashlib

import db

CR = 1e7  # rupees per crore


def _cr(x) -> float:
    return round((x or 0) / CR, 2)


def _rows(con, sql: str) -> list[dict]:
    rel = con.execute(sql)
    cols = [d[0] for d in rel.description]
    return [dict(zip(cols, r)) for r in rel.fetchall()]


def _bills(con, where: str, limit: int = 6) -> list[dict]:
    return [
        {
            "bill_id": r["work_bill_id"], "date": r["date"].isoformat(), "ward": r["ward_name"],
            "work": (r["work_description"] or "")[:120], "contractor": r["contractor_name"],
            "paid_cr": _cr(r["gross_amount"]), "head_code": r["head_code"], "bill_type": r["bill_type"],
        }
        for r in _rows(con, f"SELECT * FROM pay_all WHERE {where} ORDER BY gross_amount DESC LIMIT {limit}")
    ]


def _q(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def overspend(con) -> list[dict]:
    out = []
    for r in _rows(con, """
        SELECT b.head_code, b.head_name, b.budgeted, b.source, sum(p.gross_amount) AS paid
        FROM budget b JOIN pay p USING (head_code)
        GROUP BY ALL HAVING sum(p.gross_amount) > b.budgeted AND b.budgeted > 0
    """):
        out.append({
            "id": f"overspend:{r['head_code']}", "type": "overspend",
            "entity": {"kind": "head", "key": r["head_code"], "label": f"{r['head_code']} {r['head_name']}"},
            "metrics": {"paid_cr": _cr(r["paid"]), "budgeted_cr": _cr(r["budgeted"]),
                        "excess_cr": _cr(r["paid"] - r["budgeted"]),
                        "utilisation_pct": round(100 * r["paid"] / r["budgeted"], 1),
                        "budget_source": r["source"]},
            "score": 2 * _cr(r["paid"] - r["budgeted"]) + 10,
            "sample_bills": _bills(con, f"head_code = {_q(r['head_code'])} AND date >= DATE '{db.FY_START}'"),
        })
    return out


def spikes(con, min_cr: float = 15, ratio: float = 4) -> list[dict]:
    out = []
    for r in _rows(con, f"""
        WITH m AS (
            SELECT head_code, any_value(head_name) AS head_name, month_start, sum(gross_amount) AS amt
            FROM pay_all WHERE month_start >= DATE '{db.FY_START}' - INTERVAL 6 MONTH GROUP BY 1, 3),
        s AS (
            SELECT *, median(amt) OVER w AS med, count(*) OVER w AS k FROM m
            WINDOW w AS (PARTITION BY head_code ORDER BY month_start ROWS BETWEEN 6 PRECEDING AND 1 PRECEDING))
        SELECT * FROM s WHERE month_start >= DATE '{db.FY_START}' AND k >= 3
          AND amt >= {min_cr * CR} AND amt >= {ratio} * med
    """):
        m = r["month_start"].strftime("%Y-%m")
        out.append({
            "id": f"spike:{r['head_code']}:{m}", "type": "spike",
            "entity": {"kind": "head", "key": r["head_code"], "label": f"{r['head_code']} {r['head_name']}"},
            "metrics": {"month": m, "paid_cr": _cr(r["amt"]), "prior_median_cr": _cr(r["med"]),
                        "ratio": round(r["amt"] / r["med"], 1) if r["med"] else None},
            "score": _cr(r["amt"]),
            "sample_bills": _bills(con, f"head_code = {_q(r['head_code'])} AND month_start = DATE '{r['month_start']}'"),
        })
    return out


def year_end_rush(con, min_cr: float = 10, share: float = 0.4) -> list[dict]:
    prev_fy = int(db.FY_START[:4]) - 1
    out = []
    for r in _rows(con, f"""
        SELECT head_code, any_value(head_name) AS head_name, sum(gross_amount) AS tot,
               sum(gross_amount) FILTER (WHERE month(date) = 3) AS march
        FROM pay_all WHERE fy = {prev_fy} GROUP BY 1
        HAVING tot >= {min_cr * CR} AND march >= {share} * tot
    """):
        out.append({
            "id": f"rush:{r['head_code']}:{prev_fy}", "type": "year_end_rush",
            "entity": {"kind": "head", "key": r["head_code"], "label": f"{r['head_code']} {r['head_name']}"},
            "metrics": {"fy": f"{prev_fy}-{str(prev_fy + 1)[2:]}", "fy_paid_cr": _cr(r["tot"]),
                        "march_paid_cr": _cr(r["march"]), "march_share_pct": round(100 * r["march"] / r["tot"], 1)},
            "score": 0.8 * _cr(r["march"]),
            "sample_bills": _bills(con, f"head_code = {_q(r['head_code'])} AND fy = {prev_fy} AND month(date) = 3"),
        })
    return out


NORM = "trim(regexp_replace(regexp_replace(lower(work_description), '[^a-z ]', ' ', 'g'), '\\s+', ' ', 'g'))"


def repeat_works(con) -> list[dict]:
    out = []
    for r in _rows(con, f"""
        WITH x AS (
            SELECT *, {NORM} AS norm FROM pay_all
            WHERE NOT is_citywide AND bill_type <> 'Running'
              AND date >= (SELECT max(date) FROM pay_all) - INTERVAL 365 DAY)
        SELECT ward_key, any_value(ward_name) AS ward_name, norm,
               count(DISTINCT work_order_number) AS orders, count(*) AS bills, sum(gross_amount) AS tot,
               list(work_bill_id) AS bill_ids
        FROM x WHERE length(norm) >= 25
        GROUP BY ward_key, norm
        HAVING count(DISTINCT work_order_number) >= 2 AND max(date) >= DATE '{db.FY_START}'
    """):
        ids = ", ".join(_q(b) for b in r["bill_ids"])
        out.append({
            "id": f"repeat:{r['ward_key']}:{hashlib.sha1(r['norm'].encode()).hexdigest()[:8]}", "type": "repeat_works",
            "entity": {"kind": "ward", "key": r["ward_key"], "label": r["ward_name"]},
            "metrics": {"work_orders": r["orders"], "bills": r["bills"], "total_cr": _cr(r["tot"]),
                        "description": r["norm"][:140]},
            "score": 1.2 * _cr(r["tot"]),
            "sample_bills": _bills(con, f"work_bill_id IN ({ids})"),
        })
    return out


def concentration(con, min_cr: float = 3, share: float = 0.8) -> list[dict]:
    out = []
    for r in _rows(con, f"""
        WITH w AS (SELECT ward_key, any_value(ward_name) AS ward_name, contractor_name,
                          sum(gross_amount) AS amt, count(*) AS n
                   FROM pay WHERE NOT is_citywide GROUP BY ward_key, contractor_name),
             t AS (SELECT ward_key, sum(amt) AS tot, sum(n) AS n, count(*) AS contractors FROM w GROUP BY 1)
        SELECT w.*, t.tot, t.n AS ward_bills, t.contractors FROM w JOIN t USING (ward_key)
        WHERE t.tot >= {min_cr * CR} AND t.n >= 5 AND w.amt >= {share} * t.tot
    """):
        out.append({
            "id": f"concentration:{r['ward_key']}:{r['contractor_name']}", "type": "concentration",
            "entity": {"kind": "ward", "key": r["ward_key"], "label": r["ward_name"]},
            "metrics": {"contractor": r["contractor_name"], "contractor_paid_cr": _cr(r["amt"]),
                        "ward_paid_cr": _cr(r["tot"]), "share_pct": round(100 * r["amt"] / r["tot"], 1),
                        "contractor_bills": r["n"], "ward_bills": r["ward_bills"], "contractors": r["contractors"]},
            "score": 0.7 * _cr(r["tot"]) * r["amt"] / r["tot"],
            "sample_bills": _bills(con, f"ward_key = {_q(r['ward_key'])} AND date >= DATE '{db.FY_START}' "
                                        f"AND contractor_name = {_q(r['contractor_name'])}"),
        })
    return out


SCANNERS = [overspend, spikes, year_end_rush, repeat_works, concentration]


def scan(con) -> list[dict]:
    found = [s for fn in SCANNERS for s in fn(con)]
    for s in found:
        s["score"] = round(s["score"], 2)
    return sorted(found, key=lambda s: -s["score"])
