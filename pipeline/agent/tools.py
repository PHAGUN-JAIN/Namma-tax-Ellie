"""Read-only data tools the agent can call during the Investigate step.

All amounts are returned in crore (₹1 crore = ₹10,000,000), rounded to 2 decimals.
"""
import db
from agent.signals import CR, _cr, _q, _rows


def query_payments(con, ward_key: str = "", head_code: str = "", contractor: str = "",
                   month: str = "", limit: int = 8) -> dict:
    where = [f"date >= DATE '{db.FY_START}'"]
    if ward_key:
        where.append(f"ward_key = {_q(ward_key)}")
    if head_code:
        where.append(f"head_code = {_q(head_code)}")
    if contractor:
        where.append(f"contractor_name ILIKE {_q('%' + contractor + '%')}")
    if month:
        where.append(f"strftime(month_start, '%Y-%m') = {_q(month)}")
    if len(where) == 1:
        return {"error": "give at least one of ward_key, head_code, contractor, month"}
    w = " AND ".join(where)
    tot = _rows(con, f"SELECT count(*) AS n, sum(gross_amount) AS amt FROM pay WHERE {w}")[0]
    limit = max(1, min(int(limit or 8), 15))
    rows = _rows(con, f"""
        SELECT work_bill_id, date, ward_name, left(work_description, 100) AS work, contractor_name,
               gross_amount, head_code, bill_type
        FROM pay WHERE {w} ORDER BY gross_amount DESC LIMIT {limit}""")
    return {
        "matching_payments": tot["n"], "matching_paid_cr": _cr(tot["amt"]),
        "rows": [{"bill_id": r["work_bill_id"], "date": r["date"].isoformat(), "ward": r["ward_name"],
                  "work": r["work"], "contractor": r["contractor_name"], "paid_cr": _cr(r["gross_amount"]),
                  "head_code": r["head_code"], "bill_type": r["bill_type"]} for r in rows],
    }


def head_summary(con, code: str) -> dict:
    h = _rows(con, f"""
        SELECT any_value(head_name) AS name, mode(department) AS department, count(*) AS n,
               sum(gross_amount) AS paid, count(DISTINCT ward_key) AS wards,
               count(DISTINCT contractor_name) AS contractors
        FROM pay WHERE head_code = {_q(code)}""")[0]
    if not h["n"]:
        return {"error": f"no payments this financial year for head {code}"}
    b = _rows(con, f"SELECT budgeted, source FROM budget WHERE head_code = {_q(code)}")
    monthly = _rows(con, f"""
        SELECT strftime(month_start, '%Y-%m') AS m, sum(gross_amount) AS amt FROM pay_all
        WHERE head_code = {_q(code)} AND month_start >= DATE '{db.FY_START}' - INTERVAL 6 MONTH
        GROUP BY 1 ORDER BY 1""")
    top = _rows(con, f"""
        SELECT contractor_name, sum(gross_amount) AS amt FROM pay WHERE head_code = {_q(code)}
        GROUP BY 1 ORDER BY 2 DESC LIMIT 3""")
    return {
        "code": code, "name": h["name"], "department": h["department"], "payments": h["n"],
        "paid_cr": _cr(h["paid"]), "wards": h["wards"], "contractors": h["contractors"],
        "budgeted_cr": _cr(b[0]["budgeted"]) if b and b[0]["budgeted"] else None,
        "budget_source": b[0]["source"] if b else None,
        "monthly_cr": {r["m"]: _cr(r["amt"]) for r in monthly},
        "top_contractors": [{"name": r["contractor_name"], "paid_cr": _cr(r["amt"]),
                             "share_pct": round(100 * r["amt"] / h["paid"], 1)} for r in top],
    }


def ward_summary(con, ward_key: str) -> dict:
    w = _rows(con, f"""
        SELECT any_value(ward_name) AS name, any_value(ward_scheme) AS scheme, mode(office_area) AS office,
               count(*) AS n, sum(gross_amount) AS paid, count(DISTINCT contractor_name) AS contractors
        FROM pay WHERE ward_key = {_q(ward_key)}""")[0]
    if not w["n"]:
        return {"error": f"no payments this financial year for ward {ward_key}"}
    depts = _rows(con, f"""SELECT department, sum(gross_amount) AS amt FROM pay WHERE ward_key = {_q(ward_key)}
                           GROUP BY 1 ORDER BY 2 DESC LIMIT 5""")
    top = _rows(con, f"""SELECT contractor_name, sum(gross_amount) AS amt, count(*) AS n FROM pay
                         WHERE ward_key = {_q(ward_key)} GROUP BY 1 ORDER BY 2 DESC LIMIT 3""")
    return {
        "ward_key": ward_key, "name": w["name"], "numbering_scheme": w["scheme"], "office_area": w["office"],
        "payments": w["n"], "paid_cr": _cr(w["paid"]), "contractors": w["contractors"],
        "by_department_cr": {r["department"]: _cr(r["amt"]) for r in depts},
        "top_contractors": [{"name": r["contractor_name"], "paid_cr": _cr(r["amt"]), "bills": r["n"],
                             "share_pct": round(100 * r["amt"] / w["paid"], 1)} for r in top],
    }


def contractor_summary(con, name: str) -> dict:
    r = _rows(con, f"""
        SELECT count(*) AS n, sum(gross_amount) AS paid, count(DISTINCT ward_key) AS wards,
               count(DISTINCT head_code) AS heads, list(DISTINCT office_area) AS offices
        FROM pay WHERE contractor_name = {_q(name)}""")[0]
    if not r["n"]:
        return {"error": f"no payments this financial year to contractor {name!r} (use the exact name)"}
    return {"contractor": name, "payments": r["n"], "paid_cr": _cr(r["paid"]), "wards": r["wards"],
            "budget_heads": r["heads"], "office_areas": sorted(o for o in r["offices"] if o)[:6]}


def tenders_for(con, keyword: str, corporation: str = "") -> dict:
    where = [f"published_at >= TIMESTAMP '{db.FY_START}'", f"title ILIKE {_q('%' + keyword + '%')}"]
    if corporation:
        where.append(f"corporation = {_q(corporation)}")
    w = " AND ".join(where)
    tot = _rows(con, f"SELECT count(*) AS n, sum(coalesce(estimated_value, tender_value)) AS est FROM tenders WHERE {w}")[0]
    recent = _rows(con, f"""SELECT tender_number, corporation, left(title, 100) AS title, published_at
                            FROM tenders WHERE {w} ORDER BY published_at DESC LIMIT 5""")
    return {"keyword": keyword, "corporation": corporation or "all", "tenders": tot["n"],
            "estimated_cr": _cr(tot["est"]),
            "recent": [{"tender_number": r["tender_number"], "corporation": r["corporation"], "title": r["title"],
                        "published": r["published_at"].date().isoformat()} for r in recent]}


FUNCS = {f.__name__: f for f in [query_payments, head_summary, ward_summary, contractor_summary, tenders_for]}


def _fn(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {k: {"type": t, "description": d} for k, (t, d) in props.items()},
        "required": required}}}


SCHEMAS = [
    _fn("query_payments", "List the largest payments this financial year matching filters, with totals.",
        {"ward_key": ("string", "Ward key like '225:206'"), "head_code": ("string", "Budget head code like 'P3877'"),
         "contractor": ("string", "Part of a contractor name"), "month": ("string", "Month as YYYY-MM"),
         "limit": ("integer", "Max rows, up to 15")}, []),
    _fn("head_summary", "Budget head totals: paid, budgeted, monthly series, top contractors.",
        {"code": ("string", "Budget head code like 'P3877'")}, ["code"]),
    _fn("ward_summary", "Ward totals this financial year by department and top contractors.",
        {"ward_key": ("string", "Ward key like '225:206'")}, ["ward_key"]),
    _fn("contractor_summary", "How much one contractor was paid this financial year, across how many wards and heads.",
        {"name": ("string", "Exact contractor name")}, ["name"]),
    _fn("tenders_for", "Tenders published this financial year whose title contains a keyword.",
        {"keyword": ("string", "Word to search in tender titles, e.g. a place or road name"),
         "corporation": ("string", "One of Central, North, South, East, West (optional)")}, ["keyword"]),
]


def call(con, name: str, args: dict) -> dict:
    fn = FUNCS.get(name)
    if not fn:
        return {"error": f"unknown tool {name!r}; available: {', '.join(FUNCS)}"}
    try:
        return fn(con, **{k: v for k, v in (args or {}).items() if v not in (None, "")})
    except TypeError as e:
        return {"error": f"bad arguments for {name}: {e}"}
