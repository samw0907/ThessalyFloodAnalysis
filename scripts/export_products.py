# scripts/export_products.py
# Final deliverables in outputs/products/ (main method), for GIS use, the QGIS
# project and distribution:
#   flood_extent_<date>.gpkg    flood polygons per date (radar-detected)
#   max_extent.gpkg             maximum flood extent (peak date or >= 2 dates)
#   depth_<date>_cm.tif         water depth, Cloud-Optimised GeoTIFF, int16 cm
#   flood_origin_<date>.tif     1 = radar-detected flood, 2 = inferred in built-up areas
#   buildings_<date>.gpkg       flooded buildings with depth_m, band and source
#   extent_timeseries.csv, exposure_by_band.csv, validation_main_method.csv
# GeoPackages and GeoTIFFs are not version-controlled (regenerable); the CSVs are.
# Requires the outputs of run_analysis, run_flexth, run_exposure and run_extent_summary.
# Run from the project root: python scripts/export_products.py
import csv
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import rasterio  # noqa: E402

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.change import pair_dir, vectorise_mask  # noqa: E402
from src.pipeline.exposure import BAND_LABELS  # noqa: E402
from src.pipeline.grid import analysis_grid  # noqa: E402

DEPTH_RUN = "flexth_builtup"
CM_NODATA = -9999


def read(path):
    with rasterio.open(path) as src:
        return src.read(1)


def write_cog(array, profile, path, dtype, nodata):
    out = {k: v for k, v in profile.items() if k not in ("tiled", "compress")}
    out.update(driver="COG", dtype=dtype, nodata=nodata, compress="DEFLATE")
    with rasterio.open(path, "w", **out) as dst:
        dst.write(array.astype(dtype), 1)


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    config = load_config()
    profile = analysis_grid(config)
    out = config["paths"]["products"]
    os.makedirs(out, exist_ok=True)
    main_method = config["method"]["main"]
    summary_dir = os.path.join(config["paths"]["analysis"], "summary")

    validation_rows = []
    for pair in config["pairs"]:
        base = pair_dir(config, pair)
        date = pair["post"].replace("-", "")
        flood = read(os.path.join(base, "methods", main_method, "flood.tif")).astype(bool)
        gdf = vectorise_mask(flood, profile).assign(date=pair["post"], acquisition_utc=pair["post_time"])
        gdf.to_file(os.path.join(out, f"flood_extent_{date}.gpkg"), driver="GPKG")
        with open(os.path.join("data", "validation", f"validation_{pair['name']}.json"), encoding="utf-8") as f:
            v = json.load(f)
        scores = v["methods"][main_method]
        for ref, s in list(scores["per_reference"].items()) + [("pooled", scores["pooled"])]:
            validation_rows.append({"date": pair["post"], "reference": ref,
                                    "independent": v["references_independent"],
                                    **{k: s[k] for k in ("iou", "precision", "recall", "f1")}})

    shutil.copy(os.path.join(summary_dir, "max_extent.gpkg"), os.path.join(out, "max_extent.gpkg"))
    shutil.copy(os.path.join(summary_dir, "extent_timeseries.csv"), os.path.join(out, "extent_timeseries.csv"))

    exposure_rows = []
    for name in config["method"]["depth_pairs"]:
        pair = get_pair(config, name)
        run_dir = os.path.join(pair_dir(config, pair), "depth", DEPTH_RUN)
        date = pair["post"].replace("-", "")
        depth = read(os.path.join(run_dir, "depth_m.tif"))
        write_cog(np.where(np.isfinite(depth), np.round(depth * 100), CM_NODATA), profile,
                  os.path.join(out, f"depth_{date}_cm.tif"), "int16", CM_NODATA)
        write_cog(read(os.path.join(run_dir, "extent_origin.tif")), profile,
                  os.path.join(out, f"flood_origin_{date}.tif"), "uint8", 0)
        shutil.copy(os.path.join(run_dir, "buildings.gpkg"), os.path.join(out, f"buildings_{date}.gpkg"))
        with open(os.path.join(run_dir, "exposure.json"), encoding="utf-8") as f:
            by_band = json.load(f)["by_band"]
        for band in BAND_LABELS:
            exposure_rows.append({"date": pair["post"], "depth_band": band,
                                  **{k: by_band[k][band] for k in ("observed", "inferred", "total")}})

    write_csv(os.path.join(out, "exposure_by_band.csv"), exposure_rows)
    write_csv(os.path.join(out, "validation_main_method.csv"), validation_rows)
    for f in sorted(os.listdir(out)):
        print(f"{os.path.getsize(os.path.join(out, f)) / 1e6:8.2f} MB  {f}")


if __name__ == "__main__":
    main()
