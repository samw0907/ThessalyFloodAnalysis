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


def builtup_mask(config, buffer_m=40.0):
    """
    Cells on the analysis grid within buffer_m of a building footprint: the
    areas where SAR cannot reliably see floodwater (walls and water together
    return a bright double-bounce signal). Used as FLEXTH's exclusion mask so
    that water can be propagated into towns where the terrain allows.
    """
    from rasterio.features import rasterize
    from scipy import ndimage

    from src.pipeline.exposure import load_buildings
    from src.pipeline.grid import analysis_grid

    profile = analysis_grid(config)
    b = load_buildings(config, profile["crs"])
    shape_ = (profile["height"], profile["width"])
    touched = rasterize(((g, 1) for g in b.geometry), out_shape=shape_, transform=profile["transform"],
                        all_touched=True, dtype="uint8").astype(bool)
    radius = buffer_m / config["processing"]["spacing"]
    r = int(np.ceil(radius))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    return ndimage.binary_dilation(touched, structure=np.hypot(yy, xx) <= radius)
