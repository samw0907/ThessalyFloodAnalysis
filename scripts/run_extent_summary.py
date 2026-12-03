# scripts/run_extent_summary.py
# Flood extent time series and maximum flood extent from one method's per-date
# flood maps (default: the main method, unspider_vv_settle). Writes
# data/analysis/summary/extent_timeseries.csv, max_extent.tif (value = number
# of dates flooded), max_extent.gpkg and max_extent.json.
# The maximum extent is the union of the per-date maps: each date only covers
# its own track's footprint, so the union also extends coverage. Because a
# union also accumulates every date's false alarms, a "core" maximum extent is
# also written: flooded on the peak date, or on at least two dates
# (max_extent_core.tif / .gpkg).
# Run from the project root: python scripts/run_extent_summary.py [--method unspider_vv_settle]
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import rasterio  # noqa: E402

from src.utils.config import load_config  # noqa: E402
from src.pipeline.change import pair_dir, vectorise_mask  # noqa: E402
from src.pipeline.grid import analysis_grid, write_grid_raster  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", default="unspider_vv_settle")
    parser.add_argument("--peak", default="20230907", help="pair name of the peak date for the core extent")
    args = parser.parse_args()
    config = load_config()
    profile = analysis_grid(config)
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000
    out_dir = os.path.join(config["paths"]["analysis"], "summary")
    os.makedirs(out_dir, exist_ok=True)

    pairs = sorted(config["pairs"], key=lambda p: p["post_time"])
    count = np.zeros((profile["height"], profile["width"]), dtype=np.uint8)
    peak = np.zeros_like(count, dtype=bool)
    rows = []
    for pair in pairs:
        base = pair_dir(config, pair)
        with rasterio.open(os.path.join(base, "methods", args.method, "flood.tif")) as src:
            flood = src.read(1).astype(bool)
        with rasterio.open(os.path.join(base, "metric.tif")) as src:
            observed = np.isfinite(src.read(1))
        count += flood
        if pair["name"] == args.peak:
            peak = flood
        rows.append({"pair": pair["name"], "acquisition_utc": pair["post_time"], "track": pair["track"],
                     "direction": pair["direction"], "flooded_ha": round(float(flood.sum()) * pixel_ha, 1),
                     "sar_coverage_of_grid": round(float(observed.mean()), 3)})
    with open(os.path.join(out_dir, "extent_timeseries.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    write_grid_raster(count, profile, os.path.join(out_dir, "max_extent.tif"), dtype="uint8", nodata=0)
    vectorise_mask(count > 0, profile).to_file(os.path.join(out_dir, "max_extent.gpkg"), driver="GPKG")
    core = peak | (count >= 2)
    write_grid_raster(core, profile, os.path.join(out_dir, "max_extent_core.tif"), dtype="uint8", nodata=None)
    vectorise_mask(core, profile).to_file(os.path.join(out_dir, "max_extent_core.gpkg"), driver="GPKG")
    summary = {"method": args.method, "dates": [r["acquisition_utc"] for r in rows],
               "max_extent_ha": round(float((count > 0).sum()) * pixel_ha, 1),
               "core_max_extent_ha": round(float(core.sum()) * pixel_ha, 1),
               "core_definition": f"flooded on {args.peak} or on at least two dates",
               "flooded_on_n_dates_ha": {int(n): round(float((count == n).sum()) * pixel_ha, 1)
                                         for n in range(1, len(rows) + 1)}}
    with open(os.path.join(out_dir, "max_extent.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    for r in rows:
        print(r)
    print(summary)


if __name__ == "__main__":
    main()
