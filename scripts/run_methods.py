# scripts/run_methods.py
# Run every flood-mapping method (UN-SPIDER, single-image Otsu, change Otsu,
# GFM, calibrated ceiling) for each pair and write a comparison table to
# data/validation/method_comparison.csv.
# Requires scripts/run_analysis.py to have been run for the pairs.
# Run from the project root: python scripts/run_methods.py [pair names...]
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.change import pair_dir  # noqa: E402
from src.pipeline.methods import run_pair_methods  # noqa: E402


def main():
    config = load_config()
    pairs = [get_pair(config, n) for n in sys.argv[1:]] or config["pairs"]
    rows = []
    for pair in pairs:
        if not os.path.exists(os.path.join(pair_dir(config, pair), "flood_calibrated.tif")):
            print(f"[{pair['name']}] no analysis outputs; run scripts/run_analysis.py first")
            continue
        rows += run_pair_methods(config, pair)
    if not rows:
        return
    path = os.path.join("data", "validation", "method_comparison.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {path}")


if __name__ == "__main__":
    main()
