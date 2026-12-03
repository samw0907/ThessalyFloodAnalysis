# scripts/run_analysis.py
# Flood mapping and validation for every image pair: each method is mapped
# from the same aligned images and masks and scored against the pair's
# Copernicus EMS references. Writes the flood maps under
# data/analysis/<pair>/methods/, a summary per pair to
# data/validation/validation_<pair>.json and the comparison table
# data/validation/method_comparison.csv. The slope and settlement masks are
# built on first use.
# Run from the project root: python scripts/run_analysis.py [pair names...]
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.methods import run_pair  # noqa: E402


def main():
    config = load_config()
    pairs = [get_pair(config, n) for n in sys.argv[1:]] or config["pairs"]
    rows = [row for pair in pairs for row in run_pair(config, pair)]
    if sys.argv[1:]:
        print("Subset of pairs run: method_comparison.csv not rewritten")
        return
    path = os.path.join("data", "validation", "method_comparison.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {path}")


if __name__ == "__main__":
    main()
