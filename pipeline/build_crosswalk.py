"""Build ref/head_crosswalk.csv linking payment head codes to budget PDF codes.

Two matching strategies:

A. DIRECT: Numeric payment codes (e.g. 220602) match budget PDF codes by stripping
   the 2-digit function prefix (05-220602 → 220602). These are the same KMAS codes
   rendered differently in the two systems.

B. KEYWORD: P-prefixed payment codes (e.g. P3877 Amruth Nagarothana) are BBMP
   project codes. They map to budget heads via scheme keywords:
     - 15th/16th Finance Commission → 05-340105
     - 14th Finance Commission       → 05-340101 (or 340104)
     - SFC / State Finance Commission→ 05-340201
     - Brand Bengaluru               → 05-400401
     - CM Nava Nagarothana           → 05-400499 (capital works)
     - Amruth / AMRUT                → 05-340303
     - SIP (Strategic Infrastructure)→ 05-340302
     - Ward works / Zonal POW        → 05-400499
     - SC/ST welfare                 → 05-330501
     - OBC/BCM welfare               → 05-330502
     - MLA / Assembly grants         → 05-330402
     - SWM                           → 06-400xxx (Solid Waste capital)
     etc.

The crosswalk CSV columns:
  payment_head_code, budget_head_code, match_type, confidence

Run standalone:
    uv run build_crosswalk.py               # write ref/head_crosswalk.csv
    uv run build_crosswalk.py --force       # overwrite
"""
import csv
import re
import sys
from pathlib import Path

import db

# ---------------------------------------------------------------------------
# Keyword rules: (regex_pattern, budget_head_code, confidence)
# Applied to lower-cased payment head_name in order; first match wins.
# budget_head_code may be a comma-separated list; first existing one is used.
# ---------------------------------------------------------------------------
KEYWORD_RULES: list[tuple[str, str, float]] = [
    # Finance Commission grants
    (r"16th.{0,8}finance commission",       "05-340105",          0.85),
    (r"15th.{0,8}finance commission",       "05-340101",          0.85),
    (r"14th.{0,8}finance commission",       "05-340101",          0.80),
    (r"13th.{0,8}finance commission",       "05-340101",          0.75),
    (r"central finance commission",         "05-340101",          0.80),
    # SFC untied grants
    (r"\bsfc\b.*untied|state finance comm.*untied", "05-140103",  0.85),
    (r"state finance commission.*untied",   "05-140103",          0.85),
    (r"state finance commission",           "05-140103",          0.75),
    # T&F / reserve funds → capital works umbrella
    (r"t.*and.*f.*committee|reserve fund",  "05-400499",          0.60),
    # 18% ward works (Bhagyajyothi etc)
    (r"18per|bhagyajyothi|sooru.*neeru|neeru.*yojane", "05-400499", 0.75),
    # Special comprehensive / 7 CMC / 110 villages → SIP/GOK grants
    (r"7 cmc|1 tmc",                        "05-340203",          0.70),
    (r"110 village",                        "05-340203",          0.70),
    (r"special.*comprehensive.*development|comprehensive.*development.*bangalore",
                                            "05-340203",          0.60),
    # Water supply capital
    (r"water supply new|water supply.*capital|new.*water supply",
                                            "05-400499",          0.65),
    (r"water supply|drinking water",        "05-220801",          0.65),
    # City in charge minister / special grants
    (r"city in charge.*minister|incharge.*minister", "05-330402", 0.75),
    (r"swach.*bharat|swacha.*bharat",       "05-340203",          0.80),
    (r"special.*development.*works.*ward|development.*bangalore city",
                                            "05-400499",          0.60),

    # Scheme grants
    (r"amruth|amrut",                       "05-340303",          0.80),
    (r"brand bengaluru.*sugama|sugama sanchara", "05-400401",     0.85),
    (r"brand bengaluru.*green|green bengaluru",  "09-400301",     0.80),
    (r"brand bengaluru",                    "05-400401",          0.75),
    (r"subra bengaluru",                    "05-400499",          0.75),

    # CM/Chief Minister grant works
    (r"cm nava nagarothana.*road|nava nagarothana.*road", "05-400499", 0.80),
    (r"cm nava nagarothana.*drain|nava nagarothana.*drain", "05-400499", 0.80),
    (r"cm nava nagarothana.*swm|nava nagarothana.*solid", "06-400501", 0.80),
    (r"cm nava nagarothana.*lake|nava nagarothana.*lake", "09-400301", 0.80),
    (r"cm nava nagarothana|nava nagarothana",             "05-400499", 0.75),
    (r"nagarothana",                        "05-400499",          0.70),

    # SIP
    (r"\bsip\b.*infrastr|strategic infrastr", "05-340302",        0.80),
    (r"\bsip\b",                            "05-340302",          0.70),

    # World Bank / externally aided
    (r"world bank|externally aided",        "05-340304",          0.85),

    # SC/ST & welfare
    (r"sc[/-]?st.*welfare|sc[/-]?sp.*tsp",  "05-330501",         0.85),
    (r"obc.*welfare|bcm.*welfare",           "05-330502",         0.85),
    (r"sc[/-]?st",                           "05-330501",         0.70),

    # MLA / Commissioner / Mayor discretionary
    (r"mla grant|mla.*works",               "05-330402",          0.80),
    (r"commissioner.*discretionary|discretionary.*commissioner", "05-330402", 0.75),
    (r"mayor.*discretionary|hon.*mayor",    "05-330402",          0.75),
    (r"deputy mayor|dy\.? mayor",           "05-330402",          0.75),
    (r"assembly const.*development|assembly.*works", "05-330402", 0.70),

    # Road works (capital)
    (r"road.*capital|arterial.*road.*capital|grade separator",  "05-400499", 0.75),
    (r"road.*widening|widen.*road|footpath.*capital",           "05-400499", 0.70),
    (r"arterial.*road|sub.?arterial",       "05-220602",          0.65),

    # SWD capital
    (r"storm water drain.*capital|swd.*capital|remodelling.*valley",
                                            "05-400502",          0.75),
    (r"storm water drain|flood manag",      "05-220702",          0.65),

    # SWM capital
    (r"solid waste.*capital|swm.*capital|land.?fill.*capital",
                                            "06-400501",          0.75),

    # Lake capital
    (r"lake.*capital|kere.*capital|lake.*improvement|improv.*lake",
                                            "09-400301",          0.75),

    # Street lights capital
    (r"street light.*capital|led.*capital|provide.*street light",
                                            "05-400499",          0.70),

    # Buildings capital
    (r"construction.*hospital|build.*hospital",  "05-400499",     0.70),
    (r"construction.*school|build.*school",      "05-400499",     0.70),

    # M&R (maintenance) → revenue heads
    (r"m.*and.*r.*road|maintenance.*road|repair.*road",   "05-220602", 0.65),
    (r"m.*and.*r.*drain|maintenance.*drain",              "05-220702", 0.65),
    (r"m.*and.*r.*street.*light|maintenance.*street light", "05-220902", 0.65),
    (r"m.*and.*r.*lake|maintenance.*lake",                "05-221802", 0.65),

    # Ward works (generic)
    (r"ward works|pow works|zonal.*works|zone works",     "05-400499", 0.60),
    (r"ward no\.",                                        "05-400499", 0.55),
]


def _load_budget_codes() -> set[str]:
    path = db.REF / "budget.csv"
    if not path.exists():
        return set()
    return {r["budget_head_code"] for r in csv.DictReader(path.open())}


def build_crosswalk(force: bool = False) -> int:
    dest = db.REF / "head_crosswalk.csv"

    if not force and dest.exists() and dest.stat().st_size > 100:
        existing = list(csv.DictReader(dest.open()))
        print(f"build_crosswalk: {dest.name} already has {len(existing)} rows, skipping (--force to rebuild)")
        return 0

    budget_codes = _load_budget_codes()
    if not budget_codes:
        print("build_crosswalk: ref/budget.csv is empty, run parse_budget.py first")
        return 0

    # Build reverse lookup: suffix (without function prefix) → budget codes
    suffix_to_budget: dict[str, list[str]] = {}
    for bc in budget_codes:
        m = re.match(r"^\d{2}-(.+)$", bc)
        if m:
            suffix = m.group(1)
            suffix_to_budget.setdefault(suffix, []).append(bc)

    con = db.connect()
    pay_rows = con.execute("""
        SELECT head_code, any_value(head_name) AS head_name,
               sum(gross_amount) AS paid
        FROM pay_all
        WHERE head_code IS NOT NULL AND head_code != '-'
        GROUP BY head_code
        ORDER BY paid DESC
    """).fetchall()

    out: list[dict] = []
    unmatched: list[tuple] = []

    for code, name, paid in pay_rows:
        if not code:
            continue

        # Strategy A: direct suffix match for numeric codes
        if re.match(r"^\d", code):
            matches = suffix_to_budget.get(code, [])
            # Also try with leading zeros stripped
            matches += suffix_to_budget.get(code.lstrip("0"), [])
            if matches:
                for bc in sorted(set(matches)):
                    out.append({
                        "payment_head_code": code,
                        "budget_head_code":  bc,
                        "match_type":        "direct",
                        "confidence":        1.0,
                    })
                continue

        # Strategy B: keyword match for P-codes (and unmatched numeric codes)
        name_lower = (name or "").lower()
        matched = False
        for pattern, bc_candidates, conf in KEYWORD_RULES:
            if re.search(pattern, name_lower):
                # bc_candidates may be comma-sep; use first that exists in budget
                for bc in bc_candidates.split(","):
                    bc = bc.strip()
                    if bc in budget_codes:
                        out.append({
                            "payment_head_code": code,
                            "budget_head_code":  bc,
                            "match_type":        "keyword",
                            "confidence":        conf,
                        })
                        matched = True
                        break
                if matched:
                    break

        if not matched:
            unmatched.append((code, name, round(paid / 1e7, 1)))

    fields = ["payment_head_code", "budget_head_code", "match_type", "confidence"]
    with dest.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    matched_paid = sum(r[2] for r in pay_rows if r[0] in {x["payment_head_code"] for x in out})
    total_paid = sum(r[2] for r in pay_rows)

    print(f"build_crosswalk: {len(out)} mappings written to {dest.relative_to(db.ROOT.parent)}")
    print(f"  matched {len(out)} / {len(pay_rows)} payment codes "
          f"({100*matched_paid/total_paid:.0f}% of total spend)")
    if unmatched:
        top = sorted(unmatched, key=lambda x: -x[2])[:10]
        print(f"  top unmatched codes ({len(unmatched)} total):")
        for code, name, cr in top:
            print(f"    {code}: {name[:60]} ({cr} cr)")

    return len(out)


if __name__ == "__main__":
    build_crosswalk(force="--force" in sys.argv)
