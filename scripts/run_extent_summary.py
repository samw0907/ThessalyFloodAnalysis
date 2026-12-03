# scripts/run_extent_summary.py
# Flood extent time series and maximum flood extent from the main method's
# per-date flood maps. Writes to data/analysis/summary/:
#   extent_timeseries.csv   flooded area and radar coverage per date
#   max_extent.tif / .gpkg  maximum extent: flooded on the peak date
#                           (method.peak_pair) or on at least two dates
#   max_extent_union.tif    union of all dates (value = number of dates
#                           flooded): an upper bound, as it accumulates every
#                           date's false detections
#   max_extent.json         areas of both
# Run from the project root: python scripts/run_extent_summary.py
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


def read(path):
    with rasterio.open(path) as src:
        return src.read(1)


def main():
    config = load_config()
    profile = analysis_grid(config)
    method, peak_name = config["method"]["main"], config["method"]["peak_pair"]
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000
    out_dir = os.path.join(config["paths"]["analysis"], "summary")
    os.makedirs(out_dir, exist_ok=True)

    count = np.zeros((profile["height"], profile["width"]), dtype=np.uint8)
    peak = np.zeros_like(count, dtype=bool)
    rows = []
    for pair in sorted(config["pairs"], key=lambda p: p["post_time"]):
        base = pair_dir(config, pair)
        flood = read(os.path.join(base, "methods", method, "flood.tif")).astype(bool)
        count += flood
        if pair["name"] == peak_name:
            peak = flood
        rows.append({"pair": pair["name"], "acquisition_utc": pair["post_time"], "track": pair["track"],
                     "direction": pair["direction"], "flooded_ha": round(float(flood.sum()) * pixel_ha, 1),
                     "sar_coverage_of_grid": round(float(read(os.path.join(base, "sar_valid.tif")).mean()), 3)})
    with open(os.path.join(out_dir, "extent_timeseries.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    core = peak | (count >= 2)
    write_grid_raster(core, profile, os.path.join(out_dir, "max_extent.tif"), dtype="uint8", nodata=None)
    vectorise_mask(core, profile).to_file(os.path.join(out_dir, "max_extent.gpkg"), driver="GPKG")
    write_grid_raster(count, profile, os.path.join(out_dir, "max_extent_union.tif"), dtype="uint8", nodata=0)
    summary = {"method": method, "dates": [r["acquisition_utc"] for r in rows],
               "max_extent_ha": round(float(core.sum()) * pixel_ha, 1),
               "max_extent_definition": f"flooded on {peak_name} or on at least two dates",
               "union_extent_ha": round(float((count > 0).sum()) * pixel_ha, 1),
               "flooded_on_n_dates_ha": {int(n): round(float((count == n).sum()) * pixel_ha, 1)
                                         for n in range(1, len(rows) + 1)}}
    with open(os.path.join(out_dir, "max_extent.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    for r in rows:
        print(r)
    print(summary)


if __name__ == "__main__":
    main()
