"""Download the Vonter Parquet datasets into pipeline/raw/."""
import sys
import urllib.request
from pathlib import Path

RAW = Path(__file__).parent / "raw"
SOURCES = {
    "payments.parquet": "https://raw.githubusercontent.com/Vonter/blr-municipal-accounts/main/data/payments.parquet",
    "tenders.parquet": "https://raw.githubusercontent.com/Vonter/blr-tenders-bids/main/data/tenders.parquet",
}


def main(force: bool = False) -> None:
    RAW.mkdir(exist_ok=True)
    (RAW / "budgets").mkdir(exist_ok=True)
    for name, url in SOURCES.items():
        dest = RAW / name
        if dest.exists() and not force:
            print(f"fetch: {name} exists, skipping (use --force to refresh)")
            continue
        print(f"fetch: downloading {url}")
        tmp = dest.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(dest)

    import fetch_budget
    fetch_budget.build_budget_csv(force=force)

    import build_crosswalk
    build_crosswalk.build_crosswalk(force=force)


if __name__ == "__main__":
    main(force="--force" in sys.argv)
