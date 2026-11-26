"""Parse GBA corporation budget PDFs and write ref/budget.csv.

Each PDF covers one corporation and lists budget head codes with amounts
in Rupees Lakhs. Two layout formats appear across the five PDFs:

  Format A (West, South): code on its own line, then description line,
      then a pure-number line with the 4 columns.

  Format B (East, North, Central): code + numbers all on one line:
      "03-100101 - 50683.00 - 50683.00 112040.00"
      and the English description on the following line.

We extract the last number on the data line = Budget Estimate 2026-27
(amounts are in Lakhs; we store as rupees = × 1e5).

Run standalone:
    uv run parse_budget.py               # parse all PDFs in ../budget/
    uv run parse_budget.py --force       # overwrite even if CSV already has real rows
"""
import csv
import re
import sys
from pathlib import Path

import pdfplumber

import db

# Map filename fragment → corporation name
CORP_MAP = {
    "bccc": "Central",
    "bncc": "North",
    "bscc": "South",
    "becc": "East",
    "bwcc": "West",
}

# Budget head code: two-digit function + 6-digit account, e.g. 03-100101
CODE_RE = re.compile(r'(\d{2}-\d{6})')

# A decimal or integer number (may have commas)
NUM_RE = re.compile(r'[\d,]+\.\d+|[\d,]{2,}')


def _clean_num(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _extract_be(line: str) -> float | None:
    """Return the last number on a line (= BE 2026-27), or None."""
    nums = [_clean_num(n) for n in NUM_RE.findall(line)]
    nums = [n for n in nums if n is not None]
    return nums[-1] if nums else None


def _has_numbers(line: str) -> bool:
    return bool(NUM_RE.search(line))


def _is_english(line: str) -> bool:
    """True if line contains mostly ASCII (English description)."""
    if not line.strip():
        return False
    ascii_chars = sum(1 for c in line if ord(c) < 128)
    return ascii_chars / max(len(line), 1) > 0.5


# Keywords that mark the Payments (expenditure) section header on a page.
# East PDF uses "– PAYMENTS" (em dash); others use "Payments" or Kannada.
_PAYMENTS_MARKERS = (
    "– PAYMENTS", "- PAYMENTS", "PAYMENTS",
    "Payments", "ಪಾವ್ತಿಗಳು",
)
_RECEIPTS_MARKERS = (
    "– RECEIPTS", "- RECEIPTS", "RECEIPTS",
    "Receipts", "ಸ್ವ ೇಕೃತಿಗಳು",
)


def _page_section(txt: str) -> str | None:
    """Return 'payments', 'receipts', or None based on the dominant section header."""
    pay = any(m in txt for m in _PAYMENTS_MARKERS)
    rec = any(m in txt for m in _RECEIPTS_MARKERS)
    if pay and not rec:
        return "payments"
    if rec and not pay:
        return "receipts"
    if pay and rec:
        # Page has both headers (e.g. abstract page) — check which appears first
        first_pay = min((txt.find(m) for m in _PAYMENTS_MARKERS if m in txt), default=len(txt))
        first_rec = min((txt.find(m) for m in _RECEIPTS_MARKERS if m in txt), default=len(txt))
        return "payments" if first_pay < first_rec else "receipts"
    return None


def _payments_pages_have_ascii_codes(pdf: pdfplumber.PDF) -> bool:
    """Return True if the PDF's payments pages have ASCII-readable budget codes."""
    CODE_RE_STRICT = re.compile(r'^\d{2}-\d{6}')
    for page in pdf.pages:
        txt = page.extract_text() or ""
        if _page_section(txt) == "payments":
            for line in txt.splitlines():
                if CODE_RE_STRICT.match(line.strip()):
                    return True
    return False


def _parse_pdf(path: Path, corporation: str) -> list[dict]:
    rows: list[dict] = []
    seen: set[str] = set()

    with pdfplumber.open(path) as pdf:
        # Some PDFs (e.g. East) have CID-encoded codes on payments pages
        # but ASCII codes on receipts pages. Fall back to receipts in that case.
        use_payments = _payments_pages_have_ascii_codes(pdf)
        target_section = "payments" if use_payments else "receipts"
        if not use_payments:
            print(f"  (payments pages have CID-encoded codes; extracting from receipts section instead)")

        for page_num, page in enumerate(pdf.pages, start=1):
            txt = page.extract_text() or ""
            section = _page_section(txt)
            if section != target_section:
                continue
            lines = [l.rstrip() for l in txt.splitlines()]

            i = 0
            while i < len(lines):
                line = lines[i]
                m = CODE_RE.search(line)
                if not m:
                    i += 1
                    continue

                code = m.group(1)
                be: float | None = None
                name_parts: list[str] = []

                # Determine layout: does this line also contain numbers?
                if _has_numbers(line):
                    # Format B: code + numbers on same line
                    be = _extract_be(line)
                    # Description is the next non-empty, non-number English line
                    j = i + 1
                    while j < len(lines) and j < i + 5:
                        peek = lines[j].strip()
                        if peek and not CODE_RE.search(peek):
                            if _is_english(peek):
                                name_parts.append(peek)
                                j += 1
                                # Grab continuation lines
                                while j < len(lines) and j < i + 8:
                                    cont = lines[j].strip()
                                    if not cont or CODE_RE.search(cont) or _has_numbers(cont):
                                        break
                                    if _is_english(cont):
                                        name_parts.append(cont)
                                    j += 1
                                break
                        j += 1
                else:
                    # Format A: code alone on its line, description follows, then number line
                    # Collect description from subsequent lines
                    j = i + 1
                    while j < len(lines) and j < i + 10:
                        peek = lines[j].strip()
                        if not peek:
                            j += 1
                            continue
                        if CODE_RE.search(peek):
                            break  # hit next code
                        if _has_numbers(peek) and not any(c.isalpha() for c in peek.replace(".", "").replace(",", "").replace("-", "").replace(" ", "")):
                            # Pure number line
                            be = _extract_be(peek)
                            j += 1
                            break
                        name_parts.append(peek)
                        j += 1

                name = " ".join(p for p in name_parts if p).strip()
                name = re.sub(r'\s*-\s*$', '', name).strip()
                # Remove any residual CID sequences
                name = re.sub(r'\(cid:\d+\)', '', name).strip()

                if code not in seen and be is not None and be > 0:
                    seen.add(code)
                    rows.append({
                        "corporation": corporation,
                        "budget_head_code": code,
                        "budget_head_name": name,
                        "budget_estimate": round(be * 1e5),  # lakhs → rupees
                        "source_pdf": path.name,
                        "page": page_num,
                    })

                i += 1

    return rows


def build_budget_csv(force: bool = False) -> int:
    """Parse all PDFs in ROOT/../budget/ and write ref/budget.csv.
    Returns number of rows written (0 = skipped)."""
    dest = db.REF / "budget.csv"

    if not force:
        existing = list(csv.DictReader(dest.open()))
        real = [r for r in existing if r.get("source_pdf", "").endswith(".pdf")]
        if real:
            print(f"parse_budget: {dest.name} already has {len(real)} PDF rows, skipping (use --force)")
            return 0

    budget_dir = db.ROOT.parent / "budget"
    if not budget_dir.exists():
        print(f"parse_budget: {budget_dir} not found, skipping")
        return 0

    all_rows: list[dict] = []
    for pdf_path in sorted(budget_dir.glob("*.pdf")):
        name_lower = pdf_path.name.lower()
        corporation = next((v for k, v in CORP_MAP.items() if k in name_lower), None)
        if not corporation:
            print(f"parse_budget: skipping {pdf_path.name} (unknown corporation)")
            continue
        print(f"parse_budget: parsing {pdf_path.name} ({corporation})")
        rows = _parse_pdf(pdf_path, corporation)
        print(f"parse_budget:   → {len(rows)} head codes found")
        all_rows.extend(rows)

    if not all_rows:
        print("parse_budget: no rows extracted from any PDF")
        return 0

    fields = ["corporation", "budget_head_code", "budget_head_name",
              "budget_estimate", "source_pdf", "page"]
    with dest.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(all_rows)

    print(f"parse_budget: wrote {len(all_rows)} rows to {dest.relative_to(db.ROOT.parent)}")
    return len(all_rows)


if __name__ == "__main__":
    build_budget_csv(force="--force" in sys.argv)
