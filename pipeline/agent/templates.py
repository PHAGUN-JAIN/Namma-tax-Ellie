"""Deterministic facts, fixed investigation plans, and fallback text for each signal type."""


def inr(cr: float) -> str:
    if cr is None:
        return "unknown"
    return f"₹{cr:,.2f} crore" if abs(cr) >= 1 else f"₹{cr * 100:,.1f} lakh"


def month_name(m: str) -> str:
    import calendar
    y, mo = m.split("-")
    return f"{calendar.month_name[int(mo)]} {y}"


def facts(sig: dict, results: list[dict]) -> list[str]:
    """Plain statements the writer may use. Every number here comes from the signal or tool results."""
    m, e = sig["metrics"], sig["entity"]
    t = sig["type"]
    out = []
    if t == "spike":
        out += [f"Budget head {e['label']} paid {inr(m['paid_cr'])} in {month_name(m['month'])}.",
                f"The median for the six months before was {inr(m['prior_median_cr'])} per month.",
                f"That is {m['ratio']} times the usual monthly amount."]
    elif t == "year_end_rush":
        out += [f"Budget head {e['label']} paid {inr(m['fy_paid_cr'])} in financial year {m['fy']}.",
                f"Of that, {inr(m['march_paid_cr'])} ({m['march_share_pct']}%) was paid in March, the last month of the year."]
    elif t == "overspend":
        out += [f"Budget head {e['label']} has paid {inr(m['paid_cr'])} so far against a budget of {inr(m['budgeted_cr'])}.",
                f"That is {m['utilisation_pct']}% of the budget, {inr(m['excess_cr'])} over."]
    elif t == "repeat_works":
        out += [f"In ward {e['label']}, {m['work_orders']} separate work orders with the same description were paid "
                f"in the last 12 months, totalling {inr(m['total_cr'])}.",
                f"The description is: \"{m['description']}\"."]
    elif t == "concentration":
        out += [f"In ward {e['label']}, {m['contractor']} received {inr(m['contractor_paid_cr'])} of the "
                f"{inr(m['ward_paid_cr'])} paid this financial year ({m['share_pct']}%).",
                f"That is {m['contractor_bills']} of the ward's {m['ward_bills']} bills; "
                f"{m['contractors']} contractors were paid in the ward in total."]
    for r in results:
        res = r["result"]
        if "error" in res:
            continue
        # head_summary covers this financial year only, so skip it for last year's March rush.
        if r["name"] == "head_summary" and res.get("top_contractors") and t != "year_end_rush":
            c = res["top_contractors"][0]
            out.append(f"This financial year the head has {res['payments']} payments totalling {inr(res['paid_cr'])}; "
                       f"the largest recipient, {c['name']}, got {c['share_pct']}%.")
        elif r["name"] == "contractor_summary":
            out.append(f"Across the city, {res['contractor']} was paid {inr(res['paid_cr'])} this financial year "
                       f"over {res['payments']} payments in {res['wards']} wards.")
        elif r["name"] == "tenders_for" and res.get("tenders"):
            out.append(f"{res['tenders']} tenders this year mention \"{res['keyword']}\" in the title.")
    return out


def default_plan(sig: dict) -> list[tuple[str, dict]]:
    m, e = sig["metrics"], sig["entity"]
    if e["kind"] == "head":
        calls = [("head_summary", {"code": e["key"]})]
        if sig["type"] == "spike":
            calls.append(("query_payments", {"head_code": e["key"], "month": m["month"], "limit": 5}))
        return calls
    if sig["type"] == "concentration":
        return [("ward_summary", {"ward_key": e["key"]}), ("contractor_summary", {"name": m["contractor"]})]
    return [("ward_summary", {"ward_key": e["key"]}), ("query_payments", {"ward_key": e["key"], "limit": 5})]


FLAGGED_BECAUSE = {
    "spike": "payments under one budget head in one month were several times the usual monthly amount.",
    "year_end_rush": "a large share of a whole year's payments was made in March, the last month of the financial year.",
    "overspend": "payments under a budget head are higher than the budget for it.",
    "repeat_works": "separate work orders with the same description were paid in the same ward within a year.",
    "concentration": "one contractor received most of the money paid in a ward.",
}

EXPLANATIONS = {
    "spike": ["Several large works finished in the same month and were billed together.",
              "Grant money released by the state arrived in one instalment.",
              "Old pending bills were cleared in a batch."],
    "year_end_rush": ["Bills for works finished during the year are often cleared before the books close at the end of March.",
                      "Grant money that would lapse at year end is released in the last month."],
    "overspend": ["The budget was revised during the year and the revision is not in our budget data yet.",
                  "Bills from earlier years' works were paid from this year's head."],
    "repeat_works": ["The work was split into phases with separate work orders.",
                     "The same stretch needed repair again, for example after flooding or utility digging.",
                     "Two different roads or drains share a similar description."],
    "concentration": ["Few contractors bid for small works in this area.",
                      "One large work in the ward was given to this contractor and makes up most of the money."],
}

QUESTIONS = {
    "spike": ["Which works were these payments for, and were they completed and inspected?",
              "Why were so many payments made in the same month?"],
    "year_end_rush": ["Were the works paid in March completed before payment?",
                      "Is year-end payment the usual pattern for this head?"],
    "overspend": ["Was this budget head revised during the year?", "Where did the extra money come from?"],
    "repeat_works": ["Are these different stretches or the same one done twice?",
                     "Is the first work still under its defect liability (warranty) period?"],
    "concentration": ["How many companies bid for the works in this ward?",
                      "Were the works split into small tenders?"],
}


def write(sig: dict, fact_list: list[str]) -> dict:
    e, t = sig["entity"], sig["type"]
    titles = {
        "spike": f"Payments jumped in {month_name(sig['metrics']['month'])} under {e['key']}" if t == "spike" else "",
        "year_end_rush": f"Most of {e['key']}'s spending came in March",
        "overspend": f"{e['key']} has paid more than its budget",
        "repeat_works": f"Same work paid twice in {e['label']}",
        "concentration": f"One contractor got most of {e['label']}'s money",
    }
    return {
        "title": titles[t],
        "what_happened": " ".join(fact_list[:2]),
        "why_it_matters": " ".join(fact_list[2:4]) or "This pattern is worth checking against the works on the ground.",
        "ordinary_explanations": EXPLANATIONS[t],
        "questions_to_ask": QUESTIONS[t],
    }
