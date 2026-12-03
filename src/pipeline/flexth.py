# src/pipeline/flexth.py
"""
Run FLEXTH (Betterle & Salamon 2024, NHESS 24, 2817-2836; EC JRC, EUPL 1.2)
on a project flood map.

FLEXTH estimates water level from the DTM elevation along the wet-dry
borders of each contiguous flooded area (distance-weighted over up to 200
border pixels), and water depth = water level - DTM. Optionally it spreads
water into an exclusion (no-data) mask.

The FLEXTH script is third-party code kept unmodified at
data/external/flexth/FLEXTH.py. This module prepares its inputs on the
analysis grid, runs it with its input/output folders set, and converts the
output depth from cm to m.
"""
import glob
import os
import re

import numpy as np

DTM_NODATA = -9999.0


def prepare_inputs(config, flood, run_dir, exclusion=None):
    """
    Write FLEXTH inputs on the analysis grid to run_dir/input:
    flood.tif (0/1), dtm.tif (FABDEM, m), permanent_water.tif (JRC >= threshold)
    and, if given, exclusion.tif (0/1; triggers FLEXTH's flood expansion).
    """
    from src.pipeline.change import load_jrc_water_mask
    from src.pipeline.depth import load_dem
    from src.pipeline.grid import analysis_grid, write_grid_raster

    profile = analysis_grid(config)
    in_dir = os.path.join(run_dir, "input")
    os.makedirs(in_dir, exist_ok=True)
    write_grid_raster(flood.astype(np.uint8), profile, os.path.join(in_dir, "flood.tif"), dtype="uint8", nodata=None)
    dem = load_dem(config, profile)
    write_grid_raster(np.where(np.isfinite(dem), dem, DTM_NODATA), profile, os.path.join(in_dir, "dtm.tif"),
                      dtype="float32", nodata=DTM_NODATA)
    pw = load_jrc_water_mask(config["paths"]["jrc_water"], profile,
                             config["permanent_water"]["jrc_occurrence_threshold"])
    write_grid_raster(pw.astype(np.uint8), profile, os.path.join(in_dir, "permanent_water.tif"),
                      dtype="uint8", nodata=None)
    if exclusion is not None:
        write_grid_raster(exclusion.astype(np.uint8), profile, os.path.join(in_dir, "exclusion.tif"),
                          dtype="uint8", nodata=None)
    return in_dir


def configured_source(source, input_dir, output_dir):
    """FLEXTH source text with its input_dir / output_dir lines pointed at our folders."""
    # a function replacement keeps backslashes in Windows paths literal
    out, n = re.subn(r"^input_dir\s*=.*$", lambda _: f"input_dir  = Path(r'{input_dir}')",
                     source, count=1, flags=re.M)
    out, m = re.subn(r"^output_dir\s*=.*$", lambda _: f"output_dir = Path(r'{output_dir}')",
                     out, count=1, flags=re.M)
    if n != 1 or m != 1:
        raise RuntimeError("Could not locate input_dir/output_dir settings in the FLEXTH script")
    return out


def run_flexth(script_path, run_dir):
    """Execute the unmodified FLEXTH script on run_dir/input, writing to run_dir/output."""
    in_dir = os.path.abspath(os.path.join(run_dir, "input"))
    out_dir = os.path.abspath(os.path.join(run_dir, "output"))
    with open(script_path, encoding="utf-8") as f:
        source = configured_source(f.read(), in_dir, out_dir)
    exec(compile(source, script_path, "exec"), {"__name__": "__main__", "__file__": script_path})
    wd = glob.glob(os.path.join(out_dir, "WD_*.tif"))
    if len(wd) != 1:
        raise RuntimeError(f"Expected one FLEXTH water-depth output in {out_dir}, found {len(wd)}")
    return wd[0]


def depth_metres(wd_cm, flood_or_expanded=None):
    """
    FLEXTH water depth (cm; 0 = no flood; 9999 = permanent water) to metres,
    NaN outside the flood (or outside flood_or_expanded if given) and on
    permanent water.
    """
    wd = wd_cm.astype(np.float32)
    out = np.where((wd > 0) & (wd < 9999), wd / 100.0, np.nan).astype(np.float32)
    if flood_or_expanded is not None:
        out = np.where(flood_or_expanded, out, np.nan)
    return out


def builtup_mask(config, profile):
    """
    Cells within method.builtup_window of a building footprint (circular,
    radius = window // 2 cells): where SAR cannot reliably see floodwater.
    Passed to FLEXTH as its exclusion mask, so water can be spread into towns
    wherever the terrain lies below the nearby water level.
    """
    from scipy import ndimage

    from src.pipeline.methods import buildings_touched, circular_kernel
    return ndimage.binary_dilation(buildings_touched(config, profile),
                                   structure=circular_kernel(config["method"]["builtup_window"]))


RUNS = {"flexth_observed": False, "flexth_builtup": True}   # run name -> spread water into built-up areas


def run_depth(config, pair, run):
    """
    FLEXTH depth for the main method's flood map of a pair. Run
    'flexth_observed' estimates depth inside the radar-detected flood only;
    'flexth_builtup' also spreads water into built-up areas. Writes
    paths.analysis/<pair>/depth/<run>/depth_m.tif, extent_origin.tif
    (1 = radar-detected, 2 = inferred) and depth_stats.json.
    """
    import json

    import rasterio

    from src.pipeline.change import pair_dir
    from src.pipeline.depth import depth_stats
    from src.pipeline.grid import analysis_grid, write_grid_raster

    profile = analysis_grid(config)
    base = pair_dir(config, pair)
    with rasterio.open(os.path.join(base, "methods", config["method"]["main"], "flood.tif")) as src:
        flood = src.read(1).astype(bool)
    run_dir = os.path.join(base, "depth", run)
    exclusion = builtup_mask(config, profile) & ~flood if RUNS[run] else None
    prepare_inputs(config, flood, run_dir, exclusion=exclusion)
    with rasterio.open(run_flexth(config["depth"]["flexth_script"], run_dir)) as src:
        depth = depth_metres(src.read(1), None if RUNS[run] else flood)
    origin = np.where(np.isfinite(depth), np.where(flood, 1, 2), 0).astype(np.uint8)
    write_grid_raster(depth, profile, os.path.join(run_dir, "depth_m.tif"))
    write_grid_raster(origin, profile, os.path.join(run_dir, "extent_origin.tif"), dtype="uint8", nodata=0)
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000
    stats = {"pair": pair["name"], "run": run, "flood_method": config["method"]["main"],
             "observed_ha": round(float((origin == 1).sum()) * pixel_ha, 1),
             "inferred_ha": round(float((origin == 2).sum()) * pixel_ha, 1),
             "depth_observed": depth_stats(np.where(origin == 1, depth, np.nan), pixel_ha),
             "depth_inferred": depth_stats(np.where(origin == 2, depth, np.nan), pixel_ha)}
    with open(os.path.join(run_dir, "depth_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    return stats
