"""Download the Olist Brazilian e-commerce dataset (no Kaggle login needed).

Olist publishes the same CSVs as the Kaggle dataset in a public GitHub repo, so
we fetch them straight from there. Run:

    uv run python -m returnguard_ml.data.download
"""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

from returnguard_ml.paths import RAW_OLIST_DIR

BASE_URL = "https://raw.githubusercontent.com/olist/work-at-olist-data/master/datasets"

# File name -> minimum number of data rows, a cheap check that the download is complete.
OLIST_FILES: dict[str, int] = {
    "olist_customers_dataset.csv": 99_000,
    "olist_orders_dataset.csv": 99_000,
    "olist_order_items_dataset.csv": 112_000,
    "olist_order_payments_dataset.csv": 103_000,
    "olist_order_reviews_dataset.csv": 99_000,
    "olist_products_dataset.csv": 32_000,
    "olist_sellers_dataset.csv": 3_000,
    "product_category_name_translation.csv": 70,
}


def count_rows(path: Path) -> int:
    """Data rows in a CSV (lines minus the header). Review text can contain
    newlines inside quotes, so this is a lower bound, which is all we need."""
    with path.open("rb") as f:
        return sum(1 for _ in f) - 1


def download(dest: Path = RAW_OLIST_DIR, force: bool = False) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for name, min_rows in OLIST_FILES.items():
        target = dest / name
        if target.exists() and not force and count_rows(target) >= min_rows:
            print(f"ok      {name} (already downloaded)")
        else:
            print(f"fetch   {name}")
            urllib.request.urlretrieve(f"{BASE_URL}/{name}", target)  # noqa: S310 (fixed https URL)
            rows = count_rows(target)
            if rows < min_rows:
                raise RuntimeError(f"{name}: got {rows} rows, expected at least {min_rows}")
        saved.append(target)
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=RAW_OLIST_DIR)
    parser.add_argument("--force", action="store_true", help="download again even if present")
    args = parser.parse_args()
    download(args.dest, args.force)
    print(f"Olist data is in {args.dest}")


if __name__ == "__main__":
    main()
