# src/pipeline/depth.py
"""
DEM-based flood depth from a flood extent (FwDET-style).

The water surface at the edge of a flood is assumed to meet the ground, so
the DEM elevation along the flood boundary samples the water-surface
elevation (WSE). Each flooded cell takes the WSE of its nearest boundary cell
(Euclidean allocation), the WSE field is smoothed with a moving mean to
suppress single-cell DEM noise, and depth = WSE - DEM, with negative values
set to zero.

Boundary cells that are not true shorelines are excluded:
  - cells next to no-data (swath edge): the flood continues beyond the image;
  - cells next to permanent water: those pixels were masked, not dry.
Permanent water is therefore treated as part of the water body when the
boundary is traced.
"""
import numpy as np
from scipy import ndimage

FOUR_CONNECTED = ndimage.generate_binary_structure(2, 1)


def boundary_cells(water, invalid=None):
    """
    Flooded cells on the edge of the water body (4-connected), excluding
    edges against invalid cells (no data). The array border is not a
    shoreline (the water may continue beyond the grid). `water` should
    already include permanent water.
    """
    water = water.astype(bool)
    interior = ndimage.binary_erosion(water, structure=FOUR_CONNECTED, border_value=1)
    edge = water & ~interior
    if invalid is not None:
        touches_invalid = ndimage.binary_dilation(invalid.astype(bool), structure=FOUR_CONNECTED)
        edge &= ~touches_invalid
    return edge


def allocate_nearest(values, sources):
    """Value of the nearest source cell (Euclidean), for every cell."""
    if not sources.any():
        return np.full(values.shape, np.nan, dtype=np.float32)
    _, (rows, cols) = ndimage.distance_transform_edt(~sources, return_indices=True)
    return values[rows, cols].astype(np.float32)


def focal_mean(values, mask, size):
    """Moving mean of values over a size x size window, using only cells where mask is True."""
    if size <= 1:
        return np.where(mask, values, np.nan).astype(np.float32)
    v = np.where(mask & np.isfinite(values), values, 0.0).astype(np.float64)
    w = (mask & np.isfinite(values)).astype(np.float64)
    # zero padding: cells outside the array contribute neither value nor weight
    num = ndimage.uniform_filter(v, size=size, mode="constant", cval=0.0)
    den = ndimage.uniform_filter(w, size=size, mode="constant", cval=0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    return np.where(mask, out, np.nan).astype(np.float32)


def estimate_depth(dem, flood, permanent_water=None, invalid=None, smooth_px=5):
    """
    Flood depth (m) for each flooded cell; NaN elsewhere.

    dem: ground elevation (m) on the same grid as flood.
    flood: binary flood extent.
    permanent_water: cells masked as normal water (treated as part of the water body).
    invalid: no-data cells (SAR or DEM); boundary cells touching them are ignored.
    smooth_px: moving-mean window (cells) applied to the water surface.

    Returns (depth, wse, boundary).
    """
    flood = flood.astype(bool)
    water = flood.copy()
    if permanent_water is not None:
        water |= permanent_water.astype(bool)
    bad = ~np.isfinite(dem)
    if invalid is not None:
        bad |= invalid.astype(bool)
    boundary = boundary_cells(water, bad) & np.isfinite(dem)
    wse = allocate_nearest(np.where(np.isfinite(dem), dem, np.nan), boundary)
    wse = focal_mean(wse, water, smooth_px)
    depth = np.where(flood, np.maximum(wse - dem, 0.0), np.nan).astype(np.float32)
    return depth, np.where(flood, wse, np.nan).astype(np.float32), boundary


# --- I/O: DEM on the analysis grid and per-pair depth products ---------------

def load_dem(config, profile, source=None):
    """
    Ground elevation (m) on the analysis grid from the DEM tiles of one
    source (depth.dem_dirs[source], default depth.primary_dem). Tiles are
    mosaicked in their own CRS and then resampled bilinearly by map
    coordinates; cells without DEM data are NaN.
    """
    import glob
    import os

    import rasterio
    from rasterio.io import MemoryFile
    from rasterio.merge import merge

    from src.pipeline.grid import warp_to_grid

    source = source or config["depth"]["primary_dem"]
    tiles = sorted(glob.glob(os.path.join(config["depth"]["dem_dirs"][source], "*.tif")))
    if not tiles:
        raise FileNotFoundError(f"No DEM tiles for '{source}' in {config['depth']['dem_dirs'][source]}")
    datasets = [rasterio.open(t) for t in tiles]
    try:
        nodata = datasets[0].nodata
        mosaic, transform = merge(datasets, nodata=nodata)
        meta = dict(datasets[0].meta, transform=transform, width=mosaic.shape[2],
                    height=mosaic.shape[1], count=1, nodata=nodata)
    finally:
        for ds in datasets:
            ds.close()
    with MemoryFile() as mem:
        with mem.open(**meta) as dst:
            dst.write(mosaic[:1])
        dem = warp_to_grid(mem.name, profile)
    return dem


def depth_stats(depth, pixel_ha):
    """Summary of a depth raster over its finite (estimated) cells."""
    d = depth[np.isfinite(depth)]
    if d.size == 0:
        return {"estimated_ha": 0.0}
    q = np.percentile(d, [50, 90, 95, 99])
    return {
        "estimated_ha": round(d.size * pixel_ha, 1),
        "mean_m": round(float(d.mean()), 2),
        "median_m": round(float(q[0]), 2),
        "p90_m": round(float(q[1]), 2),
        "p95_m": round(float(q[2]), 2),
        "p99_m": round(float(q[3]), 2),
        "zero_depth_share": round(float((d == 0).mean()), 3),
    }
