# scripts/run_exposure.py
# Building exposure by depth band on each date in method.depth_pairs, from the
# FLEXTH run with water spread into built-up areas. Each building is sampled
# at its centre point. Writes buildings.gpkg (flooded buildings with depth,
# band and source) and exposure.json to data/analysis/<pair>/depth/flexth_builtup/.
# Source: 'observed' = radar-detected flood; 'inferred' = built-up area flooded via terrain.
# Run from the project root: python scripts/run_exposure.py
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rasterio  # noqa: E402

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.change import pair_dir  # noqa: E402
from src.pipeline.exposure import centroid_cells, classify_buildings, exposure_summary, load_buildings  # noqa: E402
from src.pipeline.grid import analysis_grid  # noqa: E402

RUN = "flexth_builtup"


def read(path):
    with rasterio.open(path) as src:
        return src.read(1)


def main():
    config = load_config()
    profile = analysis_grid(config)
    b = load_buildings(config, profile["crs"])
    rows, cols = centroid_cells(b.geometry.values, profile["transform"], (profile["height"], profile["width"]))
    for name in config["method"]["depth_pairs"]:
        base = pair_dir(config, get_pair(config, name))
        run_dir = os.path.join(base, "depth", RUN)
        d, source, bands = classify_buildings(rows, cols, read(os.path.join(run_dir, "depth_m.tif")),
                                              read(os.path.join(run_dir, "extent_origin.tif")))
        sar_valid = read(os.path.join(base, "sar_valid.tif")).astype(bool)
        hit = b.assign(depth_m=d, source=source, band=bands)
        hit = hit[hit["source"].notna()]
        hit.to_file(os.path.join(run_dir, "buildings.gpkg"), driver="GPKG")
        summary = {"pair": name, "run": RUN, "buildings_in_bbox": int(len(b)),
                   "buildings_with_sar_data": int(((rows >= 0) & sar_valid[rows, cols]).sum()),
                   "flooded_buildings": int(len(hit)), "by_band": exposure_summary(source, bands)}
        with open(os.path.join(run_dir, "exposure.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(f"[{name}] {summary['flooded_buildings']:,} flooded buildings: {summary['by_band']['total']}", flush=True)


if __name__ == "__main__":
    main()
