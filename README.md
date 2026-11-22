# Namma Tax Ellie — Follow Bengaluru's Money

> 🏆 **Winner — Special Category, Build with IBM Bob Challenge (November 2026)**
> Team **Outsiders**
>
> This repository is a refined rebuild of the project we submitted to the challenge. The original submission is in a separate repository.

*"Namma Tax Ellie?"* — Kannada for **"Where did our taxes go?"**

The government knows a taxpayer's income, assets, spending and savings. Namma Tax Ellie does the reverse: it shows Bengaluru's residents what their city government earns, what it spends, on what, where, and through whom — built entirely from public records.

This version covers the five city corporations of the Greater Bengaluru Authority (GBA): **Central, North, South, East and West**.

---

## The problem

Bengaluru's five city corporations have a combined budget of ₹20,217.66 crore for 2026-27. The records are public, but scattered across incompatible systems:

- **Budgets** — long PDF books, partly in Kannada, on OpenCity
- **Tenders** — on the Karnataka Public Procurement Portal (KPPP), one search at a time
- **Payments** — on the corporation's accounts portals, one bill at a time

None of these sources link to each other, and most residents can't realistically navigate them. Simple questions go unanswered: *How much was spent on drains in my ward? Who was paid? Was the same work paid for twice? Did spending spike before the financial year closed?* Without answers, holding the corporations accountable is hard.

---

## What it does

Namma Tax Ellie has three parts that work together:

### 1. Data pipeline
Downloads the public datasets, cleans them, removes contractors' personal contact details, and builds ward- and department-level summaries using [DuckDB](https://duckdb.org) over Parquet files.

### 2. The Spending Auditor — an agentic AI workflow

An AI agent runs automatically every time the data updates. It follows a seven-step workflow:

| Step | What happens |
|---|---|
| **Detect** | Finds payment records that are new since the last run |
| **Scan** | Five rule-based signals flag unusual patterns (see below) |
| **Plan** | The LLM picks which flags are most worth a resident's attention and which evidence to gather |
| **Investigate** | The LLM calls read-only data tools in a loop — payments, budget heads, wards, contractors, tenders |
| **Write** | The LLM writes a plain-language finding with ordinary explanations and questions a resident could ask |
| **Verify** | Code checks every number against the evidence and rejects any wording that implies wrongdoing. Drafts that fail go back for a rewrite (up to three attempts); if they still fail, a template is used. |
| **Publish** | Verified findings go to the site with the bills, tool calls and sources behind them |

Every run saves a full trace. The site shows it as a plain-language timeline, then what happened to each issue (why it was picked, what was checked, which drafts were rejected and why), with the raw log underneath.

**Signals scanned:**
- A budget head paid more than its budget estimate
- A sharp month-over-month spending spike for a budget head
- A large share of a head's spending falling in March (year-end rush)
- The same work description paid more than once in a ward within 12 months
- One contractor receiving the majority of a ward's payments

**Guardrails built into the pipeline:**
- Findings describe patterns and always include ordinary explanations. They never accuse a person or company.
- The verifier checks every number in the text against the evidence. Any number that isn't in the data causes a rewrite.
- A second check rejects any wording that implies fraud or wrongdoing ("fairness", "suspicious", "raise questions" and similar) — the agent describes patterns only.
- A third check makes sure each finding names the ward or budget head it's about.
- Contractor phone numbers and emails are stripped before data reaches the agent or the site.
- The agent has no write tools — it cannot modify anything outside its own output files.

### 3. Static website
Tabs for overview, departments, ward search, findings, and agent run traces. Each finding lists the bills, data queries and sources behind it, and bill IDs can be looked up on the BBMP Works Bill portal. No server needed — it's plain HTML and JavaScript reading pre-built JSON files.

---

## What this version answers

Data covers FY 2026-27 (from 1 April 2026) up to 9 November 2026.

| Question | Answer |
|---|---|
| How much has been paid out for public works this year? | ₹3,415 crore across 4,184 bills |
| Which departments received the most? | Roads & Infrastructure ₹1,296 cr · Ward works ₹1,071 cr · Storm Water Drains ₹452 cr |
| How much was spent in my ward, on what, and by whom? | Ward search: spending by department, largest payments, contractors, bill IDs |
| How much spending isn't tied to any ward? | ₹1,305 crore (38%) booked to city-wide units like CE Road Infra and CE SWD |
| What does each budget head pay, month by month? | 187 budget heads with monthly series |
| Is anything unusual? | Findings from the Spending Auditor, each with evidence and sources |
| How did the agent reach each finding? | Full step-by-step trace for every run |
| How many tenders has each corporation published? | Counts and estimated values per corporation |

---

## What public data can and can't answer

- **Answerable now:** budgets and planned income, payments to contractors by work and ward, tenders and winners, loan repayments and interest, unusual spending patterns.
- **Answerable with effort:** actual income received, linking payments to tenders, assets owned, warranty periods on works, documented wrongdoing in CAG and Lokayukta reports.
- **Not answerable from public data:** whether a work was actually done well, why decisions were made, who really owns a contractor firm, bribes or kickbacks. Data can show patterns associated with corruption, never corruption itself.

[DATA_SOURCING.md](DATA_SOURCING.md) covers how to get each missing dataset, what's blocking it, and the RTI requests to file.

---

## Known limits

- **Budget figures aren't loaded yet** — the budget-vs-paid comparison and over-budget signal are inactive until budget CSV rows are entered manually.
- **Only works bills are included** — operations spending, salaries and running costs aren't yet covered.
- **Wards use the old BBMP numbering** in the payment records (198, 225 or 243 wards), not the new 369 GBA wards.
- **Payments don't record which corporation paid** — grouped by old BBMP zone, or by corporation where the paying office's name says so.
- **Departments come from keyword rules** and may mis-classify some budget heads.

---

## Tech stack

| Part | Technology |
|---|---|
| Data pipeline | Python 3.11+, [uv](https://docs.astral.sh/uv/), [DuckDB](https://duckdb.org) over Parquet |
| Agent | Plain Python — no agent framework. Tool calling, structured JSON output, deterministic fallback. |
| LLM | [Ollama](https://ollama.com) (default `mistral-nemo`; `llama3.2` is about 3× faster with plainer text), schema-constrained JSON output. Falls back to templates when no model is running. |
| Website | Static HTML + vanilla JavaScript + [Chart.js](https://www.chartjs.org). No build step, no server. |
| Payments data | [Vonter/blr-municipal-accounts](https://github.com/Vonter/blr-municipal-accounts) — scraped from the BBMP IFMS and Works Bill portals |
| Tenders data | [Vonter/blr-tenders-bids](https://github.com/Vonter/blr-tenders-bids) — scraped from KPPP |
| Budget data | PDFs from [OpenCity](https://opencity.in) — manually extracted to CSV |

---

## Run it locally

**Requires:** [uv](https://docs.astral.sh/uv/) · [Ollama](https://ollama.com) with `mistral-nemo` (optional — works offline without it)

```sh
git clone https://github.com/PHAGUN-JAIN/Namma-tax-Ellie.git
cd Namma-tax-Ellie/pipeline
uv run run.py                      # fetch data, build summaries, run the agent
uv run run.py --full               # agent rescans all signals, not just new payments
cd ../site && python3 -m http.server 8765   # open http://localhost:8765
```

| Option | Effect |
|---|---|
| `ELLIE_LLM=none` | Offline mode — full pipeline without any LLM |
| `ELLIE_MODEL=llama3.2` | Use a different Ollama model (faster, plainer text) |
| `--refresh` | Re-download the source datasets |
| `--max-issues N` | Max issues to investigate per run (default 5) |
| `--max-calls N` | Max tool calls per issue (default 6) |

A full run takes about 4–5 minutes with `mistral-nemo` and about 1–2 minutes with `llama3.2`.

### Adding budget data

Enter rows from the corporation PDF budget books into `pipeline/ref/budget.csv`:

```
corporation,budget_head_code,budget_head_name,budget_estimate,source_pdf,page
West,P3877,Amruth Nagarothana,1500000000,bwcc-budget-2026-27.pdf,142
```

`budget_estimate` is in rupees. Once rows exist, the site shows budget vs. paid, and the over-budget signal activates automatically.

---

## Project layout

```
intent.md, design.md        problem statement, design decisions and roadmap
DATA_SOURCING.md            how to get the missing data, blockers, RTI plan
AGENTS.md, .bob/            guidance for coding agents working on this repo
pipeline/
  run.py                    entry point: fetch → build → agent
  fetch.py                  downloads Parquet datasets from Vonter
  db.py                     DuckDB in-memory views: pay, budget, tenders
  build.py                  writes site/data/*.json
  ref/
    departments.csv         keyword rules mapping budget heads to departments
    budget.csv              hand-entered budget estimates (optional)
  raw/budgets/              put downloaded budget book PDFs here (not committed)
  agent/
    workflow.py             detect → scan → plan → investigate → write → verify → publish
    signals.py              five rule-based signal functions
    tools.py                read-only data tools the LLM calls
    verify.py               number-check and insinuation-check on drafted findings
    templates.py            offline fallback text and investigation plans
    llm.py                  Ollama client with structured JSON output
site/
  index.html, app.js        static website (no build step)
  trace.js                  agent run trace view
  data/                     generated JSON: summaries, findings, agent run traces
```

---

## Future scope

Full details in [design.md](design.md#roadmap).

**Phase 2 — complete the government's "tax return"** *(static site, no backend; data plan in [DATA_SOURCING.md](DATA_SOURCING.md))*
Extract the five corporations' full budget books (income, salaries, debt service), add operations spending already scraped by Vonter, build one finance page per corporation, map old wards to the 369 GBA wards, and link CAG/Lokayukta findings to specific works. Add weekly automated updates via GitHub Actions.

**Phase 3 — citizens fill the gaps** *(needs a small backend)*
Residents can attach photos and a status to any paid work. An RTI helper agent drafts applications for questions the data can't answer, with exact bill IDs and work order numbers filled in. A ward chat answers questions using the same verified data tools.

**Phase 4 — outcomes and other agencies**
Sahaaya grievance trends per ward before and after works. Expand to BWSSB, BDA, BESCOM and BMRCL, which each have different data availability.

---

## Data and license

Payment and tender data come from the [Vonter](https://github.com/Vonter) datasets, published under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/). Namma Tax Ellie's derived data in `site/data/` is also published under ODbL. Contractor phone numbers and emails are removed before publication.
