# scripts/compare_depth.py
# Compare FLEXTH and FwDET water depth, both computed inside the main method's
# radar-detected flood (no expansion into built-up areas), with Copernicus EMS
# waterDepthA rasters. EMS depth is itself a DEM-based model (FABDEM), so this
# is a consistency check, not validation. Writes depth/fwdet_m.tif per pair and
# data/analysis/depth_comparison_flexth_fwdet_ems.json.
# Requires: python scripts/run_flexth.py
# Run from the project root: python scripts/compare_depth.py
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from rasterio.enums import Resampling  # noqa: E402

from src.utils.config import load_config  # noqa: E402
from src.pipeline.change import load_jrc_water_mask  # noqa: E402
from src.pipeline.depth import estimate_depth, load_dem  # noqa: E402
from src.pipeline.grid import analysis_grid, warp_to_grid, write_grid_raster  # noqa: E402

EMS = {"20230907": ["EMSR692_AOI01_DEL_MONIT02_v4"],
       "20230912": ["EMSR692_AOI02_DEL_MONIT01_v3", "EMSR692_AOI03_DEL_MONIT01_v3",
                    "EMSR692_AOI04_DEL_MONIT01_v3", "EMSR692_AOI05_DEL_MONIT02_v3"]}
EMS_FLOOR_M = 0.15                      # EMS depth classes start at 0.15 m
BANDS = [(0, 0.6), (0.6, 1.5), (1.5, 2.4), (2.4, 99)]


def read(path):
    with rasterio.open(path) as src:
        return src.read(1)


def pct(a):
    return [round(float(x), 2) for x in np.nanpercentile(a, [50, 90, 99])]


def compare(est, ems):
    o = np.maximum(est, EMS_FLOOR_M)
    return {"p50_p90_p99": pct(est), "bias_m": round(float((o - ems).mean()), 2),
            "mae_m": round(float(np.abs(o - ems).mean()), 2), "r": round(float(np.corrcoef(o, ems)[0, 1]), 2),
            "median_by_ems_band": [round(float(np.median(est[(ems >= lo) & (ems < hi)])), 2)
                                   if ((ems >= lo) & (ems < hi)).any() else None for lo, hi in BANDS]}


def main():
    cfg = load_config()
    prof = analysis_grid(cfg)
    dem = load_dem(cfg, prof)
    pw = load_jrc_water_mask(cfg["paths"]["jrc_water"], prof, cfg["permanent_water"]["jrc_occurrence_threshold"])
    out = {}
    for pair, prods in EMS.items():
        d = os.path.join(cfg["paths"]["analysis"], pair)
        flood = read(os.path.join(d, "methods", cfg["method"]["main"], "flood.tif")).astype(bool)
        invalid = read(os.path.join(d, "sar_valid.tif")) == 0
        flexth = read(os.path.join(d, "depth", "flexth_observed", "depth_m.tif"))
        fwdet, _, _ = estimate_depth(dem, flood, permanent_water=pw & ~invalid, invalid=invalid, smooth_px=5)
        write_grid_raster(fwdet, prof, os.path.join(d, "depth", "fwdet_m.tif"))
        for prod in prods:
            tif = os.path.join(cfg["ems"]["dir"], prod, prod.replace("_v", "_waterDepthA_v") + ".tif")
            ems = warp_to_grid(tif, prof, Resampling.average)
            both = np.isfinite(ems) & np.isfinite(flexth) & flood
            e = ems[both]
            row = {"overlap_ha": round(float(both.sum()) * 0.04), "ems_p50_p90_p99": pct(e),
                   "flexth": compare(flexth[both], e), "fwdet": compare(fwdet[both], e),
                   "ems_band_ha": [round(float(((e >= lo) & (e < hi)).sum()) * 0.04) for lo, hi in BANDS]}
            out[f"{pair}_{prod.split('_')[1]}"] = row
            print(pair, prod.split("_")[1], json.dumps(row))
    with open(os.path.join(cfg["paths"]["analysis"], "depth_comparison_flexth_fwdet_ems.json"), "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
