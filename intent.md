# Namma Tax Ellie: Intent

## Problem

Bengaluru's five city corporations under the Greater Bengaluru Authority (GBA) spend over ₹20,000 crore a year (combined 2026-27 budget outlay: ₹20,217.66 crore). The data on how that money is allocated and spent is technically public, but it is scattered across budget PDFs, procurement portals, and payment portals. None of these sources link to each other, and most citizens can't realistically read them.

Without that link, residents can't answer simple questions about their own ward:

- How much was budgeted for roads, drains, or waste?
- How much of it was tendered, and to whom?
- How much was actually paid out?
- Did complaints in the area go down afterwards?

## Goal

Build a public platform where anyone in Bengaluru can follow the money from **budget allocation → tender → payment → outcome** for each GBA corporation, by **department** and by **ward**. The platform should make gaps visible (underspending, overspending, delays, repeat works) so that citizens, activists, and journalists can hold the corporations accountable.

## Scope

**In scope**
- The five GBA city corporations: Central, North, South, East, West.
- Two levels of granularity:
  - **Department level**: budget heads and departments (e.g. Roads & Infrastructure, Solid Waste Management, Health, Storm Water Drains).
  - **Ward level**: allocation, tenders, payments, and grievances per ward.
- Financial years from 2026-27 onward (the first GBA budgets). Pre-GBA BBMP data may be included later as historical context, clearly labelled.

**Out of scope (for now)**
- Other agencies spending in the city: BWSSB, BESCOM, BMTC, BDA, BMRCL, B-SMILE, and state government departments.
- Project-level tracking of individual works (may come later, since tender and payment data supports it).
- Collecting new citizen reports. The first version uses existing public data only.

## Audience

Anyone in Bengaluru. The platform must serve all of these users:

| User | What they need |
|---|---|
| Residents | Plain-language summaries of their ward and corporation, readable on a phone without any budget knowledge |
| Activists and RWAs | Comparisons across wards and departments, budget vs. actual spending, evidence they can cite |
| Journalists and researchers | Raw data downloads, source links for every number, clear methodology |

Kannada and English support is expected because many source documents and users are Kannada-first.

## Data sources

| Stage | Source | Existing scraped datasets |
|---|---|---|
| Allocation | Corporation budget books and speeches (PDF), mirrored on [OpenCity](https://opencity.in/) | None in structured form |
| Procurement | KPPP portal, eProcurement portal | [Vonter/blr-tenders-bids](https://github.com/Vonter/blr-tenders-bids), [Vonter/tender-sir](https://github.com/Vonter/tender-sir), [dakshinsiva/civic-trace](https://github.com/dakshinsiva/civic-trace) |
| Payments | IFMS portal, Works Bill portal | [Vonter/blr-municipal-accounts](https://github.com/Vonter/blr-municipal-accounts) |
| Outcomes | Sahaaya grievance app | [Vonter/bbmp-citizen-grievances](https://github.com/Vonter/bbmp-citizen-grievances), [Vonter/gba-report-card](https://github.com/Vonter/gba-report-card) |
| Context | Janaagraha budget analyses, CAG audit reports, RTI responses | n/a |

Before depending on any existing dataset, check its license, update frequency, and coverage.

## Principles

- **Every number links to its source.** Users can trace any figure back to the original document or portal record.
- **Show uncertainty.** When budget, tender, and payment records are matched heuristically, mark the match as inferred and show its confidence.
- **Neutral presentation.** Show the data and the gaps. Don't accuse individuals or contractors.
- **Open by default.** Publish the cleaned datasets and the code openly so others can verify and reuse them.
- **Reuse before rebuilding.** Build on existing open datasets and coordinate with their maintainers where possible.

## Known risks

- **No common identifier across stages.** Budget heads, tenders, and bills have to be matched on department, ward, description, and amount. Some links will be fuzzy or impossible.
- **Budget books are PDFs**, partly in Kannada. Table extraction will need manual verification.
- **Actuals lag by about two years** in budget books. Current spending has to come from payment portals.
- **Ward boundaries changed** with the GBA restructuring, which complicates comparisons with BBMP-era data.
- **Source portals may change or go offline.** Scrapers can break, and data may need archiving.

## Success criteria for the first version

- All five corporations' 2026-27 budgets parsed into structured data at the department and budget-head level.
- Tender and payment data mapped to corporation, department, and ward.
- A ward page and a department page that show budgeted vs. tendered vs. paid, each with source links.
- A measured match rate between budget heads and payments, so the size of the linkage gap is known.
- Downloadable datasets with documented methodology.

## Open questions

- Do the payment and tender records reliably carry ward numbers, or only descriptions that mention wards?
- How granular are the budget books by ward? Are there ward-specific allocations, or only city-wide heads?
- Hosting, update cadence, and who maintains the platform over time.
- Whether to partner with OpenCity, Janaagraha, or the Vonter datasets' maintainer instead of building in isolation.
