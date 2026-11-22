# Namma Tax Ellie: Design

This design targets a working build in about 30 minutes for the challenge. The theme is agentic multi-step workflow execution. Anything that doesn't fit that time box is listed under [Roadmap](#roadmap).

## Decisions

| # | Decision | Choice |
|---|---|---|
| 1 | What gets linked in v1 | Budget ↔ payments, joined exactly on the budget head code. Tenders are shown as context per corporation and department, with links to [CivicTrace](https://civictrace-bengaluru.vercel.app) for tender-level detail. |
| 2 | Hosting | Static site. The agent runs in the data pipeline, not in the browser, so no server is needed. |
| 3 | Frontend | A single `index.html` with vanilla JS and Chart.js from a CDN. No build step, no framework. |
| 4 | City-wide spending in the ward view | Shown as a separate "city-wide" figure, never apportioned to wards. |
| 5 | Budget book extraction | Extracted to CSV and checked by a person. Each row keeps its source page number. |

## What the data looks like

These findings come from querying the Vonter datasets on 2026-11-22.

- **Payments** ([blr-municipal-accounts](https://github.com/Vonter/blr-municipal-accounts)): 91,352 work bill payments since 2015. In 2026 there are 5,479 rows totalling ₹4,000 crore, and every row has a `budget_head` and a ward.
  - Budget heads carry codes, e.g. `P3877 Amruth Nagarothana`, `220602 Repairs & Maintenance Arterial and Sub Arterial Roads`. 2026 has 205 distinct heads.
  - Wards follow three old numbering schemes (`225`, `198`, `243`), not the new 369-ward GBA map.
  - 38% of 2026 money (₹1,517 crore) is booked to `special` city-wide units such as `CE Road Infra` (₹537 crore) and `CE SWD` (₹466 crore).
  - There is no corporation field. Paying officer (`ddo_name`) values still name old BBMP zones (Mahadevapura, Bommanahalli, Yelahanka, …).
  - Only works bills are included. Salaries and running costs are not.
  - Rows include contractor mobile numbers and emails.
- **Tenders** ([blr-tenders-bids](https://github.com/Vonter/blr-tenders-bids)): the `department` field names each corporation directly (e.g. "Bengaluru West City Corporation").
- **Budget books**: PDFs on OpenCity. The site blocks scripted downloads (HTTP 403), so the files have to be downloaded manually into `pipeline/raw/budgets/`.

Both datasets are under ODbL with share-alike, so Namma Tax Ellie's derived data is published under ODbL too.

## Architecture

```
            ┌───────────────────── pipeline (Python, uv, DuckDB) ─────────────────────┐
 Vonter     │  fetch.py ──► build.py ──────────────► site/data/*.json                 │
 parquet ──►│                 │  aggregates by          ▲                             │
 budget.csv │                 │  dept / ward / head     │                             │
            │                 ▼                         │                             │
            │            agent/ (auditor workflow) ─────┘  site/data/findings.json    │
            └──────────────────────────────────────────────────────────────────────────┘
                                         │
                                         ▼
                        site/index.html  (static, reads JSON)
```

Run it locally with `cd pipeline && uv run run.py`, then `python3 -m http.server -d site`. Later, a weekly GitHub Actions job can run the same command and publish to GitHub Pages.

## Agentic workflow: the Spending Auditor

The agent runs after the aggregates are built. It works through these steps, and each step's output is the next step's input. Every run writes a trace to `site/data/agent_runs/<timestamp>.json` so the workflow is visible on the site.

| Step | What it does | How |
|---|---|---|
| 1. Detect | Find what changed since the last run: new payments, new budget heads, wards with new spending | Deterministic diff against the previous run's snapshot |
| 2. Scan | Score candidate issues with rule-based signals (listed below) | DuckDB queries |
| 3. Plan | Pick the top issues worth investigating and decide which evidence to gather for each | LLM, given the signal list |
| 4. Investigate | Call tools in a loop to gather evidence for each issue | LLM tool use, max 6 calls per issue |
| 5. Write | Write a finding in plain English and Kannada: what happened, the evidence, ordinary explanations, and source links | LLM |
| 6. Verify | Check every amount and count in the text against the evidence, check the ward or head is named, and reject wording that suggests wrongdoing. Failed drafts go back to the model with the reasons (up to 3 attempts), then fall back to a template. | Deterministic: regex number extraction and a banned-phrase list |
| 7. Publish | Append verified findings to `findings.json` | Deterministic |

**Signals scanned in step 2:**
- Paid exceeds budgeted for a budget head (only when budget data exists for it).
- A sharp month-over-month jump in spending for a budget head or ward.
- Year-end rush: a large share of a head's spending falls in March.
- Repeat works: similar work descriptions paid more than once in the same ward within 12 months.
- Concentration: one contractor receives most of a ward's or a head's payments.

**Tools available to the agent in step 4:**
- `query_payments(filters)`: matching payment rows, with source portal links.
- `head_summary(budget_head)`: budgeted vs. paid, monthly series.
- `ward_summary(ward)`: totals by department and the top works in that ward.
- `tenders_for(corporation, department)`: recent tenders and their values.

**LLM provider:** `agent/llm.py` talks to a local Ollama model (default `mistral-nemo`; `llama3.2` is faster but writes plainer text), using schema-constrained JSON output. If Ollama isn't running or `ELLIE_LLM=none` is set, steps 3–5 fall back to templates: the top-scored signals are investigated with fixed queries and written from fixed sentence templates. The pipeline always completes, and the demo works offline.

**Guardrails:**
- Findings describe patterns and list ordinary explanations alongside them. They never accuse a person or company.
- Contractor phone numbers and emails are dropped before any data reaches the agent or the site.
- The agent only reads data. It has no tools that write anywhere except its own output files.

## Data model

Precomputed JSON files in `site/data/`:

| File | Contents |
|---|---|
| `summary.json` | FY 2026-27 totals: budgeted (where known), paid, city-wide share, last update time |
| `departments.json` | Per department: budgeted, paid, utilisation %, top budget heads |
| `heads.json` | Per budget head: code, name, department, budgeted, paid, monthly series |
| `wards.json` | Per ward: name, numbering scheme, paid by department, top works |
| `citywide.json` | Spending booked to city-wide units, by unit |
| `tenders.json` | Tender counts and values by corporation and department |
| `findings.json` | Verified agent findings with evidence and source links |

**Reference tables** in `pipeline/ref/`, edited by hand:
- `departments.csv`: keyword rules that map budget heads and paying-officer names to a department (Roads, Storm Water Drains, Electrical, Lakes, Solid Waste, Horticulture, Health, Other).
- `budget.csv`: `corporation, budget_head_code, budget_head_name, budget_estimate, source_pdf, page`. Optional. When it's empty, the site shows paid amounts only.

**Time window:** financial year 2026-27, i.e. payments dated from 2026-04-01.

## Site

One page with tabs:

- **Overview:** total paid this FY, city-wide share, spending by department as a bar chart, latest agent findings.
- **Departments:** a table of departments with budgeted, paid, and utilisation. Click a row to see its budget heads and a monthly chart.
- **Wards:** search by ward name. Shows paid by department and top works. City-wide spending appears as a separate note, not added to the ward total.
- **Findings:** agent findings, each with its evidence table, source links, and a link to the agent run trace.
- **About:** sources, methodology, limits, license.

English first. Kannada strings are kept in a dictionary so they can be filled in, and agent findings include Kannada text when the LLM is available.

## Simplifications for v1

These are deliberate, and the site states them on the About tab:

- **Wards use the ward name and numbering scheme from the payment records.** There is no crosswalk to the 369 GBA wards yet.
- **Payments are grouped by old BBMP zone, not corporation**, because the payment data has no corporation field. Tenders are grouped by corporation.
- **Departments come from keyword rules**, so some heads will land in "Other".
- **Utilisation compares works budget heads to works payments only.**

## Build plan (about 30 minutes)

| Time | Step | Done when |
|---|---|---|
| 0–5 min | Scaffold `pipeline/` (uv project, DuckDB) and `site/`. `fetch.py` downloads the two Parquet files. | Both Parquet files in `pipeline/raw/` |
| 5–12 min | `build.py`: drop contact columns, filter FY 2026-27, map departments, write the JSON files | JSON files load and totals match the probe queries |
| 12–22 min | `agent/`: signals, tools, workflow loop, template fallback, verify step, run trace | `findings.json` has verified findings with no LLM running |
| 22–30 min | `index.html` + `app.js`: tabs, tables, charts, findings | Site runs on `localhost` with real data |

**If time runs short, cut in this order:** Kannada strings, the repeat-works signal, the monthly charts, the tenders tab.

## What public data can and can't answer

This sets the boundary for every later phase. Citizens' questions fall into three groups.

**1. Answerable from public data**
- How much was budgeted, and for what (budget books).
- Where the money is planned to come from: property tax, state grants, fees, borrowing (budget book estimates).
- What was paid, to which contractor, for which work, in which ward, on what date (payments portal).
- What was tendered, who bid, and who won (KPPP).
- Loan repayments and interest (budget books).
- Patterns such as spending spikes, repeat works, or one contractor dominating a ward (derived).

**2. Answerable with effort**
- Actual income received, not just estimated: annual accounts. These may not be online yet for the new corporations, so this may need RTI.
- Linking a payment to its tender and work order: no common ID, so fuzzy matching is needed.
- Assets the corporation owns (land, buildings, vehicles): asset registers, usually only through RTI.
- Whether a work is still under its defect liability (warranty) period: contract documents, partly attached to payment records.
- Documented wrongdoing: CAG audit reports and Lokayukta cases, which are PDFs that need matching to works and contractors by a person.

**3. Not answerable from public data**
- Whether the work was actually done, and done well. Records show payment, not the road's condition.
- Why a decision was made: internal files, available only through RTI, and partly.
- Who really owns a contractor firm, and any links to officials or politicians. Many contractors are individuals or sole proprietors with no public ownership records.
- Bribes and kickbacks. These are never recorded. Data shows patterns associated with corruption, never corruption itself.

Group 1 is Namma Tax Ellie's core. Group 2 is worked through phase by phase. Group 3 is handled by citizen reports and RTI (Phase 3), not by claims from data.

## Roadmap

### Phase 2: complete the government's "tax return" (static site, no backend)

Goal: for each corporation, one page showing what it earns, spends, owes, and pays in interest, planned vs. actual.

- **Budget books → `budget.csv`:** revenue receipts, capital receipts, expenditure by department and head, salaries and pensions, loan repayments, interest. The agent does a first extraction pass, then a person checks it. Each row keeps its PDF page reference.
- **Operations spending** from the DC bills dataset (already scraped by Vonter): parks upkeep, security and housekeeping, Indira Canteen, stray dog and mosquito control. ₹174 crore in FY 2026-27 up to 6 Nov.
- **Corporation finance page:** income by source, spending by department and type (works, operations, salaries, debt service), budget vs. actual.
- **Ward crosswalk:** map old wards to the 369 GBA wards by area overlap using OpenCity boundaries.
- **Paying office → corporation mapping.**
- **Tenders:** link to CivicTrace per ward and department, or add single-bidder and price-vs-estimate views.
- **Audit layer:** CAG and Lokayukta findings matched by a person to works, contractors, and budget heads, each with a citation.
- **Weekly GitHub Actions run** and GitHub Pages deploy.

### Phase 3: citizens fill the gaps (needs a small backend)

Phase 3 adds a small backend (serverless functions and a database) next to the static site. The static site stays the main read path.

**Citizen reports on works**
- Any bill or work order page gets a "Report on this work" button. A resident adds photos, a location, the date, and a status: done well, done poorly, not done, or can't find it.
- Reports are moderated before they're shown. Faces and number plates are blurred, and location and date are checked against the bill's ward.
- Reports become an outcome signal: the agent can flag works that were paid in full but reported "not done" by several residents.
- Abuse controls: one report per person per work, rate limits, and phone verification without showing the number publicly.

**RTI helper agent**
- When a question falls in group 2 or 3 (for example, "Was the work on this bill inspected?"), the agent drafts an RTI application under the RTI Act 2005. The draft names the right public authority and Public Information Officer, cites the exact bill ID, work order number, and budget head, and asks for specific documents (measurement book, completion certificate, inspection report).
- The citizen reviews, signs, and files it themselves. Namma Tax Ellie never files on their behalf.
- Citizens can upload replies (optional). The agent extracts the answer and attaches it to the relevant work as a new source, which moves that question from group 3 to group 1.
- This is a multi-step agent workflow: detect the gap → identify the authority → draft → (citizen files) → track deadlines (30 days, then first appeal) → ingest the reply.

**Ask about your ward**
- A chat box that answers questions using the same read-only tools as the Spending Auditor, with the same number verification before it replies.

### Phase 4: outcomes and depth

- Sahaaya grievance data per ward, before and after works.
- Other agencies (BWSSB, BESCOM, BDA, BMRCL) — see below.
- Kannada versions of all pages and findings.

---

## Expanding to other agencies

The five GBA corporations are Namma Tax Ellie's starting point because machine-readable payment data already exists for them (Vonter's scraped Parquet files). Every other major agency in Bengaluru has a different data situation. This section documents what each one would take.

### Why expanding is not straightforward

Each agency is a blocker on four independent dimensions:

| Dimension | What's needed | Current state for GBA corporations |
|---|---|---|
| **Payment data** | A machine-readable record of what was paid, to whom, for what, in which geography | Vonter Parquet files, updated periodically |
| **Budget data** | Approved estimates per head, in a parseable format | PDFs on OpenCity (manual entry into `budget.csv`) |
| **Geography** | A ward or zone key that lets spending be shown on a map | Old BBMP ward numbers in the payment records |
| **Tender data** | Published procurement records to cross-reference payments | Vonter Parquet from KPPP; most agencies also publish on KPPP |

For any new agency, **all four** must be resolved before the pipeline and site can show meaningful data. The pipeline's architecture (one `fetch.py` download, one `db.connect()` view, one `build.py` aggregation) is designed to extend to new sources — the code barrier is low once the data barrier is cleared.

---

### BWSSB — Bengaluru Water Supply and Sewerage Board

**What they spend:** water supply infrastructure, sewerage networks, treatment plants, connections. Budget ~₹2,500 crore/year.

**Blockers:**
- **Payment data:** BWSSB publishes a works portal but it has no bulk export and no known scrape. Payment records are only available bill-by-bill. Requires either a dedicated scraper or an RTI request for the full dataset.
- **Budget data:** BWSSB tables its own annual budget; the PDF is on its website but the structure is different from corporation budget books (project-based, not head-code-based). The head-code join used in `db.py` will not work directly.
- **Geography:** BWSSB uses its own division and sub-division zones, not ward numbers. There is no published crosswalk to GBA wards. Approximate mapping by area overlap is possible but lossy.
- **Tenders:** BWSSB publishes on KPPP, so the existing tender Parquet may already contain BWSSB rows — worth checking.

**Minimum viable step:** check whether the Vonter tenders dataset includes BWSSB department rows. If yes, tenders can be shown immediately with no new scraping.

---

### BESCOM — Bangalore Electricity Supply Company

**What they spend:** power distribution infrastructure, street lights, substations. Budget ~₹8,000 crore/year (mostly pass-through energy cost; capital works are a smaller share).

**Blockers:**
- **Payment data:** BESCOM is a Karnataka Power Corporation subsidiary; its procurement payments are not on a public portal comparable to the BBMP works bill system. No known scraped dataset. RTI is the most likely route.
- **Budget data:** BESCOM files accounts with KERC (the electricity regulator), not with the state government budget process. Format is entirely different — tariff petitions, not budget books.
- **Geography:** BESCOM uses its own circles and subdivisions. Ward-level breakdown does not appear in any public record.
- **Tenders:** Published on KPPP for larger works; worth filtering the tender dataset.

**Assessment:** BESCOM is the hardest agency to add. The regulatory accounting structure and lack of a works-bill portal mean the data gaps cannot be closed by scraping alone. Likely requires a formal data request or sustained RTI campaign.

---

### BDA — Bengaluru Development Authority

**What they spend:** layout formation, infrastructure for new areas, land acquisition, the Peripheral Ring Road and similar large projects. Budget ~₹3,000 crore/year.

**Blockers:**
- **Payment data:** BDA has a finance department portal but no public bulk export. Payments are project-based, not ward-based, because BDA works outside the existing ward boundaries. RTI or a data-sharing agreement needed.
- **Budget data:** BDA tables its own budget with the state government; PDFs are available. Structure is project-centric rather than head-code-centric, so the current join approach needs adaptation (project ID as the key instead of `head_code`).
- **Geography:** BDA's jurisdiction is the Bengaluru Metropolitan Area, which overlaps with but is not identical to GBA. Its projects span multiple old wards and sometimes cross corporation boundaries. Ward-level attribution is not meaningful for BDA; layout or project-level is the right grain.
- **Tenders:** BDA publishes on KPPP. Vonter's tender dataset likely includes BDA rows.

**Minimum viable step:** filter the tender dataset for BDA rows and show tender counts and values per project type. This requires no new data collection.

---

### BMRCL — Bangalore Metro Rail Corporation Limited

**What they spend:** metro construction, rolling stock, land acquisition, operations subsidy. Budget ~₹5,000–8,000 crore/year (varies by phase of construction).

**Blockers:**
- **Payment data:** BMRCL is a Special Purpose Vehicle (joint venture between state and central governments). It is not subject to the same public accounts portal requirements as corporations. Payments are disclosed only in annual reports and CAG audit reports, not in a machine-readable portal.
- **Budget data:** BMRCL publishes detailed project reports and annual accounts, but in PDF form with project-level (not head-code-level) breakdowns.
- **Geography:** Metro lines and stations are geographic, but the payment geography is corridor-based (Phase 2A, Phase 3, etc.), not ward-based. Ward-level attribution requires spatial intersection of metro corridors with ward polygons.
- **Tenders:** Published on KPPP for civil and systems contracts; Vonter may already have them.

**Assessment:** BMRCL data is the most structured of the non-corporation agencies (annual reports are detailed) but the least amenable to the current pipeline's ward-centric model. A project-centric view — amount spent per corridor, per contractor — is achievable from annual reports, but requires PDF extraction rather than a live portal feed.

---

### Recommended sequencing

Given the blockers above, the realistic order for adding agencies is:

1. **Tender data for all agencies (now):** Filter the existing Vonter tenders Parquet for BWSSB, BDA, BESCOM, BMRCL rows. No new data collection. Shows procurement activity per agency immediately.
2. **BWSSB payments (Phase 4 or via RTI):** Most similar to the corporation model. Build a dedicated scraper for the BWSSB works portal, or file an RTI for the payment dataset. Adapt the head-code join for BWSSB's budget structure.
3. **BDA payments (Phase 4):** Project-centric data model. Needs a parallel pipeline branch with `project_id` as the key instead of `head_code`. Budget PDFs are available to parse.
4. **BMRCL (Phase 4+):** PDF-only source for now. Useful for a "how much has been spent on each metro phase" view, but cannot support ward-level or contractor-level analysis without better source data.
5. **BESCOM (requires regulatory reform or sustained RTI):** No viable public data path without a formal request to KERC or BESCOM. Defer until a data partner or government API exists.

### What doesn't change

The pipeline's core pattern — `fetch.py` downloads a source, `db.py` creates a view, `build.py` writes JSON, `agent/` scans for signals — works for any tabular payment dataset. Adding an agency is primarily a data acquisition and schema-mapping problem, not an engineering problem. The reference tables (`ref/departments.csv`, `ref/budget.csv`) already use a `corporation` column, so multi-agency data can live in the same tables with a new `agency` column.
