# scripts/run_flexth.py
# Water depth with FLEXTH for a pair's flood map (default: the UN-SPIDER VV
# method output). Writes data/analysis/<pair>/depth/flexth_<method>/depth_m.tif
# and depth_stats.json. By default no exclusion mask is passed, so FLEXTH
# estimates depth inside the mapped flood only. With --builtup-buffer-m N, cells
# within N m of a building are passed as the exclusion mask and FLEXTH spreads
# water into them where the terrain allows (output folder suffix _builtupN).
# Run from the project root:
#   python scripts/run_flexth.py <pair> [<pair> ...] [--method unspider_vv] [--builtup-buffer-m 40]
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import rasterio  # noqa: E402

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.change import pair_dir  # noqa: E402
from src.pipeline.depth import depth_stats  # noqa: E402
from src.pipeline.flexth import builtup_mask, depth_metres, prepare_inputs, run_flexth  # noqa: E402
from src.pipeline.grid import analysis_grid, write_grid_raster  # noqa: E402

FLEXTH_SCRIPT = os.path.join("data", "external", "flexth", "FLEXTH.py")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pairs", nargs="+")
    parser.add_argument("--method", default="unspider_vv")
    parser.add_argument("--builtup-buffer-m", type=float, default=None)
    args = parser.parse_args()
    config = load_config()
    profile = analysis_grid(config)
    exclusion, suffix = None, ""
    if args.builtup_buffer_m is not None:
        exclusion = builtup_mask(config, args.builtup_buffer_m)
        suffix = f"_builtup{int(args.builtup_buffer_m)}"
    for name in args.pairs:
        pair = get_pair(config, name)
        with rasterio.open(os.path.join(pair_dir(config, pair), "methods", args.method, "flood.tif")) as src:
            flood = src.read(1).astype(bool)
        run_dir = os.path.join(pair_dir(config, pair), "depth", f"flexth_{args.method}{suffix}")
        excl = None if exclusion is None else (exclusion & ~flood)
        prepare_inputs(config, flood, run_dir, exclusion=excl)
        t0 = time.time()
        wd_path = run_flexth(FLEXTH_SCRIPT, run_dir)
        with rasterio.open(wd_path) as src:
            depth = depth_metres(src.read(1), None if excl is not None else flood)
        write_grid_raster(depth, profile, os.path.join(run_dir, "depth_m.tif"))
        # 1 = flood observed by SAR, 2 = water inferred by FLEXTH expansion
        origin = (flood & np.isfinite(depth)).astype("uint8") + 2 * (~flood & np.isfinite(depth)).astype("uint8")
        write_grid_raster(origin, profile, os.path.join(run_dir, "extent_origin.tif"), dtype="uint8", nodata=0)
        stats = {"pair": name, "flood_method": args.method, "builtup_buffer_m": args.builtup_buffer_m,
                 "runtime_min": round((time.time() - t0) / 60, 1),
                 "flexth_output": os.path.basename(wd_path),
                 "flooded_observed_ha": round(float(flood.sum()) * 0.04, 1),
                 "flooded_inferred_ha": round(float((origin == 2).sum()) * 0.04, 1),
                 "depth_observed": depth_stats(np.where(origin == 1, depth, np.nan), 0.04),
                 "depth_inferred": depth_stats(np.where(origin == 2, depth, np.nan), 0.04)}
        with open(os.path.join(run_dir, "depth_stats.json"), "w", encoding="utf-8") as f:
            json.dump(stats, f, indent=2)
        print(f"[{name}] FLEXTH depth: {stats}", flush=True)


if __name__ == "__main__":
    main()
