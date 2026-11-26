"""Shared DuckDB connection with cleaned views over the raw datasets.

Views:
  pay_all  every payment, contact details dropped, with derived columns
  pay      payments in the current financial year (FY_START onward)
  budget   budget estimates per head code, from ref/budget.csv (may be empty)
  tenders  tenders issued by the five GBA city corporations
"""
import csv
from pathlib import Path

import duckdb

ROOT = Path(__file__).parent
RAW = ROOT / "raw"
REF = ROOT / "ref"
SITE_DATA = ROOT.parent / "site" / "data"

FY_START = "2026-04-01"
FY_LABEL = "2026-27"
CORPORATIONS = ["Central", "North", "South", "East", "West"]

WORKS_BILL_PORTAL = "https://accounts.bbmp.gov.in/PublicView/?l=1"
PAYMENTS_DATASET = "https://github.com/Vonter/blr-municipal-accounts"
TENDERS_DATASET = "https://github.com/Vonter/blr-tenders-bids"
CIVICTRACE = "https://civictrace-bengaluru.vercel.app"

# Old BBMP zones that still appear in paying-officer (DDO) names.
OLD_ZONES = [
    ("Mahadevapura", r"mahadevapura"),
    ("Bommanahalli", r"bom+anahalli"),
    ("Yelahanka", r"yel[a]?hanka"),
    ("Rajarajeshwari Nagar", r"rajarajeshwari"),
    ("Dasarahalli", r"dasarahalli"),
    ("East", r"\beast zone"),
    ("West", r"\bwest zone"),
    ("South", r"\bsouth zone"),
]


def _sql_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _department_case(text_expr: str) -> str:
    with open(REF / "departments.csv") as f:
        rows = list(csv.DictReader(f))
    whens = " ".join(
        f"WHEN regexp_matches({text_expr}, {_sql_str(r['pattern'])}) THEN {_sql_str(r['department'])}"
        for r in rows
    )
    return f"CASE {whens} ELSE 'Other' END"


def _office_case(expr: str) -> str:
    whens = [
        f"WHEN regexp_matches({expr}, '{c.lower()} corporation') THEN '{c} Corporation'" for c in CORPORATIONS
    ]
    whens += [f"WHEN regexp_matches({expr}, {_sql_str(p)}) THEN {_sql_str(z + ' zone')}" for z, p in OLD_ZONES]
    return "CASE " + " ".join(whens) + " ELSE 'City-wide office' END"


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    payments = RAW / "payments.parquet"
    tenders = RAW / "tenders.parquet"
    text = "lower(coalesce(CASE WHEN ward_scheme='special' THEN ward_name END, '') || ' ' || coalesce(ddo_name,'') || ' ' || coalesce(budget_head,''))"
    con.sql(f"""
        CREATE VIEW pay_all AS
        SELECT
            date, year, month, work_bill_id, job_number, work_order_number, work_order_date,
            work_description, work_order_title, bill_type, category, budget_head,
            regexp_extract(budget_head, '^(\\S+)', 1) AS head_code,
            trim(regexp_replace(budget_head, '^\\S+\\s*', '')) AS head_name,
            trim(regexp_replace(contractor_name, '\\s+', ' ', 'g')) AS contractor_name, ddo_name, gross_amount, net_amount, deduction_amount,
            ward_number, ward_name, ward_scheme,
            ward_scheme = 'special' AS is_citywide,
            CASE WHEN ward_scheme = 'special' THEN NULL
                 ELSE ward_scheme || ':' || ward_number END AS ward_key,
            {_department_case(text)} AS department,
            {_office_case("lower(coalesce(ddo_name,''))")} AS office_area,
            CASE WHEN month(date) >= 4 THEN year(date) ELSE year(date) - 1 END AS fy,
            date_trunc('month', date)::DATE AS month_start
        FROM read_parquet('{payments}')
        WHERE gross_amount IS NOT NULL
    """)
    con.sql(f"CREATE VIEW pay AS SELECT * FROM pay_all WHERE date >= DATE '{FY_START}'")
    crosswalk_path = REF / "head_crosswalk.csv"
    if crosswalk_path.exists() and crosswalk_path.stat().st_size > 100:
        con.sql(f"""
            CREATE VIEW budget AS
            WITH crosswalk AS (
                SELECT payment_head_code AS head_code,
                       budget_head_code,
                       TRY_CAST(confidence AS DOUBLE) AS confidence
                FROM read_csv('{crosswalk_path}', header=true, all_varchar=true)
            ),
            budget_raw AS (
                SELECT budget_head_code,
                       any_value(budget_head_name) AS head_name,
                       sum(TRY_CAST(budget_estimate AS DOUBLE)) AS budgeted,
                       string_agg(DISTINCT source_pdf || ' p.' || page, '; ') AS source
                FROM read_csv('{REF / "budget.csv"}', header=true, all_varchar=true)
                GROUP BY 1
            )
            SELECT c.head_code,
                   b.head_name,
                   b.budgeted,
                   b.source,
                   c.confidence
            FROM crosswalk c
            JOIN budget_raw b ON c.budget_head_code = b.budget_head_code
        """)
    else:
        con.sql(f"""
            CREATE VIEW budget AS
            SELECT budget_head_code AS head_code,
                   any_value(budget_head_name) AS head_name,
                   sum(TRY_CAST(budget_estimate AS DOUBLE)) AS budgeted,
                   string_agg(DISTINCT source_pdf || ' p.' || page, '; ') AS source,
                   1.0 AS confidence
            FROM read_csv('{REF / "budget.csv"}', header=true, all_varchar=true)
            GROUP BY 1
        """)
    con.sql(f"""
        CREATE VIEW tenders AS
        SELECT source, tender_number, title, category, status_label, published_at,
               estimated_value, tender_value, award_amount, bidder_count,
               regexp_extract(department, 'Bengaluru (\\w+) City Corporation', 1) AS corporation
        FROM read_parquet('{tenders}')
        WHERE department LIKE 'Bengaluru % City Corporation'
    """)
    return con
