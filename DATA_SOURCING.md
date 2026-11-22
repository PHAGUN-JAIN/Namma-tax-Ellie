# Data sourcing plan

How Namma Tax Ellie can get the data it doesn't have yet, what's blocking each source, and what to do about it.

All checks below were run on 2026-11-22. Facts marked **(verified)** were checked against the live source or dataset. Facts marked **(to verify)** are leads that haven't been tested yet.

## Ground rules

- **Don't bypass blocks.** No CAPTCHA solving, no login sharing, no evading bot protection. If a site blocks scripts, download by hand or ask the publisher for access.
- **Be polite to government portals.** At most one request per second, cache everything, and re-fetch only what changed.
- **Keep the source for every number:** a URL, a document and page, or an RTI reply reference.
- **Keep personal data out:** no contractor phone numbers, emails, bank accounts or GSTINs on the public site.
- **Respect licenses.** The Vonter datasets are ODbL with share-alike, so Namma Tax Ellie's derived data is ODbL too.

## Summary

| Data | Status | What's blocking it | Strategy | Effort |
|---|---|---|---|---|
| **Budget books** (5 corporations) | ❌ Missing | OpenCity returns HTTP 403 to all scripted requests | Download by hand; ask OpenCity for bulk access; extract the tables and have a person check them | Medium |
| **Property tax collected** | ❌ Missing | Not in the payments portal's receipts data; collected through a separate system | Budget books for estimates; GBA press releases for zone totals; RTI for ward-level figures | Medium |
| **State and central grants received** | ❌ Missing | Not in any scraped dataset | Budget books (estimates); state budget documents (to verify); RTI for actual releases | Medium |
| **Actual income and spending** (annual accounts) | ❌ Missing | Not found online for BBMP or GBA | RTI; credit rating reports if municipal bonds are issued | High |
| **Operations spending** (DC bills) | ⚠️ Available, not built | Engineering time only | Add to the pipeline | Low |
| **Salaries and pensions** | ❌ Missing | Not published bill by bill | Budget book totals; RTI for actuals | Medium |
| **Tender award amounts** | ❌ Missing | Empty in the dataset since 2024 | Reuse CivicTrace's approach (comparative statements); ask Vonter | Medium |
| **Tender ↔ payment link** | ❌ Missing | No shared ID | Payment attachments include agreement and work order PDFs; extract the tender number from them | High |
| **Debt and interest** | ❌ Missing | Only in budget books | Budget books; bond and credit rating documents if issued | Low, after budgets |
| **Assets owned** | ❌ Missing | Asset registers not published | RTI | High |
| **Old ward → 369 GBA wards** | ❌ Missing | Boundary files are on OpenCity (403) | Download by hand; GBA delimitation notification; KGIS (to verify) | Medium |
| **Paying office → corporation** | ❌ Missing | Payment records don't name the corporation | Derive from the wards each office pays into, once the ward mapping exists | Low |
| **Citizen complaints** (Sahaaya) | ⚠️ Available, not built | Engineering time only | Add the Vonter dataset | Low |
| **CAG audit findings** | ❌ Missing | PDFs, need matching by a person | Download from CAG; match paragraphs to works, contractors and heads | Medium |
| **Lokayukta cases** | ❌ Missing | Scattered, mostly news reports and orders | Track by hand with citations | Medium |
| **Contractor ownership** | ❌ Missing | Many contractors are individuals; company records are behind paid or CAPTCHA services | Look up companies one at a time; never publish guesses | High |
| **Whether works were done** | ❌ Not in any record | Not recorded | Citizen reports (Phase 3) | High |

## By section of the government's "tax return"

### 1. Income: what the government gets

**Budget books (estimates).** Each corporation's budget book lists revenue receipts (property tax, fees, rent), grants, borrowing and municipal bonds.
- **Blocker (verified):** OpenCity hosts the 2026-27 budget books and speeches. Its homepage, its CKAN API (`/api/3/action/package_search`) and its file downloads all return HTTP 403 to scripts, even with a browser user agent. Its `robots.txt` uses Cloudflare content signals.
- **Strategy:**
  1. Download the five budget books by hand from OpenCity into `pipeline/raw/budgets/`.
  2. Email OpenCity (run by Oorvani Foundation and DataMeet) to explain the project and ask for bulk or API access, or for the files to be mirrored somewhere scriptable.
  3. Check the GBA and corporation websites for the same PDFs (to verify).
- **Watch out:** the budgets presented on 27–28 March 2026 needed state government approval, and that approval was still pending when the financial year began ([The Hindu](https://www.thehindu.com/news/cities/bangalore/bengaluru-corporations-budgets-await-government-approval-as-fy2627-begins/article70812230.ece)). Record which version each figure comes from: presented, approved or revised.

**Property tax actually collected.**
- **Blocker (verified):** the payments portal's receipts dataset holds only ₹59.2 crore for FY 2026-27, mostly shop rent, advertisement fees and betterment levy. Property tax isn't in it. For scale, BBMP collected ₹4,930 crore in property tax in 2024-25 ([Indian Express](https://indianexpress.com/article/cities/bangalore/civic-body-collects-record-crore-property-taxes-2024-25-9945331/)).
- **Strategy:**
  1. City and corporation totals from budget books (estimate) and from official press statements, which have given zone-wise collection figures before ([Bangalore Mirror](https://bangaloremirror.indiatimes.com/bangalore/others/mahadevapura-zone-tops-bbmp-tax-collection-chart/articleshow/115873101.cms)). Cite each statement.
  2. Ward-level collection and arrears through RTI to each corporation's revenue department.
  3. Don't scrape the property tax payment portal. It's built for individual owners, and scraping it risks exposing personal data.

**Grants from the state and central governments.**
- **Strategy:** budget books for estimates. The Karnataka state budget's Urban Development Department grant documents may show allocations to the GBA (to verify). Use RTI for amounts actually released and their dates.

### 2. Budget: what's planned per department

Same budget books as above.
- **Strategy:**
  1. Extract the tables with a PDF table tool. Have the agent do a first pass that maps rows to budget head codes.
  2. A person checks every row against the PDF page before it's used. Each row keeps `source_pdf` and `page`.
  3. Start with the top 20 heads per corporation by amount, which likely cover most of the money, then widen.
- **Blocker:** PDF quality. Parts are in Kannada, and tables may be scanned images that need OCR.

### 3. Spending: what the government pays out

**Works payments.** ✅ Built, from [Vonter/blr-municipal-accounts](https://github.com/Vonter/blr-municipal-accounts).

**Operations spending (DC bills).**
- **Status (verified):** already scraped in the same Vonter repository. ₹174.3 crore in FY 2026-27 through 6 November: parks maintenance, security and housekeeping, Indira Canteen, stray dog control, mosquito control, data entry operators.
- **Strategy:** add `dc-bills.parquet` to `fetch.py`, map its budget heads to departments, and show it next to works spending. No new sourcing needed.

**Salaries and pensions.**
- **Blocker (verified):** DC bills include only ₹13.1 crore under salary-like heads this year. Regular staff salaries aren't paid through this public portal.
- **Strategy:** budget book totals (planned). RTI for actual salary and pension spending by department and month.

### 4. Tenders: what's being contracted

**Tender list, bidders and winners.** ✅ Available in [Vonter/blr-tenders-bids](https://github.com/Vonter/blr-tenders-bids).

**Award amounts.**
- **Blocker (verified):** for the GBA corporations and BBMP, `award_amount` is empty for every tender published in 2024, 2025 and 2026. 1,062 of 3,444 tenders in 2023 have it. `bidder_count` and `awarded_bidders` are filled for all of them.
- **Strategy:**
  1. [CivicTrace](https://github.com/dakshinsiva/civic-trace) gets winning prices from KPPP's published comparative statements. Reuse its data with attribution, or reuse its approach.
  2. Open an issue on the Vonter repository to ask whether the award field changed on KPPP.

**Linking tenders to payments.**
- **Blocker:** payments and tenders share no ID.
- **Lead (verified):** every FY 2026-27 payment has a `work_order_number`. Its `files` metadata lists attachments such as the administrative sanction, technical sanction, agreement and work order PDFs, with a documented way to build their URLs.
- **Strategy (to verify):**
  1. Download the agreement or work order PDF for a sample of 50 payments, slowly.
  2. Check whether they contain the KPPP tender number.
  3. If they do, extract it for all payments. That gives a real join key, and a clean link from tender to contract to payment.

### 5. Balance sheet: debt, interest, assets, reserves

**Debt and interest.**
- **Strategy:** budget books list loan repayments and interest. The 2026-27 state budget said the corporations will issue municipal bonds ([ET Realty](https://realty.economictimes.indiatimes.com/news/infrastructure/karnataka-cm-siddaramaiah-unveils-vision-for-bengaluru-as-the-worlds-most-liveable-city/129190575)). If they do, the offer documents and credit rating reports are public, and normally include audited financial statements. Watch for these.

**Annual accounts (actual income and spending, reserves).**
- **Blocker:** no published annual accounts were found for BBMP or the GBA corporations.
- **Strategy:** RTI to each corporation's finance department for the latest audited annual accounts: income and expenditure statement, balance sheet, receipts and payments. Also check whether the Karnataka state audit department publishes audit reports on them (to verify).

**Assets owned (land, buildings, vehicles).**
- **Strategy:** RTI for the fixed asset register of each corporation. Expect partial or slow replies. Start with one corporation.

### 6. Accountability records

**CAG audit reports.**
- **Status (verified):** CAG's Karnataka Local Bodies reports are downloadable as PDFs. Past reports covered BBMP road and drain works and stormwater management. In 2025 CAG recommended recovering ₹1,229 crore from contractors and officials over faulty BBMP works from 2017 to 2022 ([The Hindu](https://www.thehindu.com/news/cities/bangalore/cag-recommends-recovery-of-1229-crore-from-contractors-and-officials-over-faulty-works-in-bbmp-no-money-recovered/article69964884.ece)).
- **Strategy:** download the reports and extract paragraphs that name works, contractors, budget heads or wards. A person confirms each match before it's shown. Each match keeps its report number, paragraph and page.

**Lokayukta cases.**
- **Strategy:** track by hand from official orders and press reports, with citations. Only show cases with an official document behind them.

**Contractor ownership.**
- **Blocker:** many contractors are individuals or sole proprietors, with no public ownership record. Company records (MCA) and GST lookups are behind fees or CAPTCHAs.
- **Strategy:** look up companies one at a time and by hand, only for contractors in published findings. Never publish an inferred link between a contractor and an official or politician. This follows the same rule CivicTrace uses.

### 7. Outcomes: did the money work

**Citizen complaints (Sahaaya).**
- **Status (verified):** [Vonter/bbmp-citizen-grievances](https://github.com/Vonter/bbmp-citizen-grievances) has grievance category, date, ward and status. The data file downloads normally. ODbL.
- **Strategy:** add it to the pipeline and compare complaint trends in a ward before and after large works.

**Whether works were actually done.** No public record exists. This needs citizen reports (Phase 3 in [design.md](design.md#roadmap)).

### 8. Reference data

**Ward boundaries and the 369-ward mapping.**
- **Blocker:** the boundary files are on OpenCity (403).
- **Strategy:** download them by hand from OpenCity. Alternatives: the GBA ward delimitation notification, or the Karnataka GIS portal, KGIS (to verify). Then map old wards to new ones by area overlap.

**Paying office → corporation.**
- **Strategy:** no new data needed. Once wards are mapped to corporations, assign each paying office (DDO) to the corporation it pays most of its ward money into. Flag offices that pay across corporations.

## RTI plan

The RTI Act 2005 gives 30 days for a reply. If there's no reply or it's inadequate, a first appeal goes to the First Appellate Authority within 30 days, and a second appeal to the Karnataka Information Commission within 90 days. Section 4(1)(b) of the Act also requires authorities to publish key financial information without being asked, which supports any request for annual accounts.

First batch, one application per corporation (5 corporations × 4 = 20 applications):

| Request | Public Information Officer | Unlocks |
|---|---|---|
| Audited annual accounts for the latest year: income and expenditure, balance sheet, receipts and payments | Finance department | Actual income and spending, reserves, debt |
| Property tax demand, collection and arrears by ward, FY 2025-26 and 2026-27 to date | Revenue department | Income by ward |
| Grants received from the state and central governments, by scheme, with release dates | Finance department | Grants actually received |
| Salary and pension expenditure by department and month, FY 2026-27 to date | Finance or administration | Salaries |

Track each application: date filed, reference number, reply due date, appeal dates, and reply documents. Store replies in `pipeline/raw/rti/` with their reference numbers so they can be cited on the site.

## People to contact

| Who | Ask |
|---|---|
| OpenCity (Oorvani Foundation and DataMeet) | Bulk or API access to budget books and ward boundaries |
| Vonter, maintainer of the payments, tenders and grievance datasets | Whether award amounts changed on KPPP; plans for budget data; possible collaboration |
| CivicTrace (Dakshin Raj Siva) | Reuse of award amounts and ward placement for tenders |
| Janaagraha | Their structured 2026-27 budget analysis data, if shareable |

## Order of work

1. **Now, no blockers:** add DC bills (operations spending) and Sahaaya complaints.
2. **This week:** download the budget books and ward boundaries by hand; extract the top 20 budget heads per corporation; email OpenCity.
3. **Next:** test the agreement PDF lead on a sample of 50 payments; build the ward mapping and assign paying offices to corporations.
4. **In parallel:** file the 20 RTI applications. Replies take at least 30 days, so start early.
5. **Ongoing:** CAG and Lokayukta matching, and contractor checks for published findings only.
