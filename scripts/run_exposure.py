# scripts/run_exposure.py
# Building exposure by depth band for a FLEXTH depth run, with each building
# sampled at its centre point. Reads
# data/analysis/<pair>/depth/<run>/depth_m.tif and extent_origin.tif, and writes
# buildings.gpkg (flooded buildings with depth, band and source) and
# exposure.json in the same folder. Source: 'observed' = in SAR-observed flood,
# 'inferred' = only in water FLEXTH spread into built-up areas.
# Run from the project root: python scripts/run_exposure.py <pair> [<pair> ...] [--run flexth_unspider_vv_builtup40]
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rasterio  # noqa: E402

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.change import pair_dir  # noqa: E402
from src.pipeline.exposure import centroid_cells, classify_buildings, exposure_summary, load_buildings  # noqa: E402
from src.pipeline.grid import analysis_grid  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pairs", nargs="+")
    parser.add_argument("--run", default="flexth_unspider_vv_builtup40")
    args = parser.parse_args()
    config = load_config()
    profile = analysis_grid(config)
    b = load_buildings(config, profile["crs"])
    shape_ = (profile["height"], profile["width"])
    rows, cols = centroid_cells(b.geometry.values, profile["transform"], shape_)
    for name in args.pairs:
        pair = get_pair(config, name)
        run_dir = os.path.join(pair_dir(config, pair), "depth", args.run)
        with rasterio.open(os.path.join(run_dir, "depth_m.tif")) as src:
            depth = src.read(1)
        origin_path = os.path.join(run_dir, "extent_origin.tif")
        if os.path.exists(origin_path):
            with rasterio.open(origin_path) as src:
                origin = src.read(1)
        else:  # run without expansion: every estimated cell is observed flood
            origin = (depth == depth).astype("uint8")
        with rasterio.open(os.path.join(pair_dir(config, pair), "metric.tif")) as src:
            sar_valid = src.read(1) == src.read(1)
        d, source, bands = classify_buildings(rows, cols, depth, origin)
        n_seen = int(((rows >= 0) & sar_valid[rows, cols]).sum())
        hit = b.assign(depth_m=d, source=source, band=bands)
        hit = hit[hit["source"].notna()]
        hit.to_file(os.path.join(run_dir, "buildings.gpkg"), driver="GPKG")
        summary = {"pair": name, "run": args.run, "buildings_in_bbox": int(len(b)),
                   "buildings_with_sar_data": n_seen, "flooded_buildings": int(len(hit)),
                   "by_band": exposure_summary(source, bands)}
        with open(os.path.join(run_dir, "exposure.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(json.dumps(summary, indent=1), flush=True)


if __name__ == "__main__":
    main()
