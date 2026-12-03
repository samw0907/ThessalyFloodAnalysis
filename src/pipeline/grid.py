# src/pipeline/grid.py
"""
The common analysis grid.

Each Sentinel-1 pass is geocoded by SNAP onto its own grid, whose origin is
set by that acquisition's footprint and is not snapped to a common lattice,
so rasters from different dates (and tracks) start at different map
coordinates. Every raster used in the analysis (pre- and post-event
backscatter, masks, DEM, depth) is therefore resampled by map coordinates
onto one grid covering the processing bbox, with its origin on a multiple of
the pixel spacing. Arrays are never differenced by index across grids.
"""
import math

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds


def snapped_grid(bounds, spacing):
    """
    (transform, width, height) of a grid covering bounds (left, bottom,
    right, top) whose edges lie on multiples of spacing.
    """
    left, bottom, right, top = bounds
    left = math.floor(left / spacing) * spacing
    bottom = math.floor(bottom / spacing) * spacing
    right = math.ceil(right / spacing) * spacing
    top = math.ceil(top / spacing) * spacing
    width = int(round((right - left) / spacing))
    height = int(round((top - bottom) / spacing))
    return from_origin(left, top, spacing, spacing), width, height


def analysis_grid(config):
    """Raster profile of the project analysis grid (float32, NaN nodata)."""
    crs = CRS.from_epsg(config["processing"]["crs"])
    spacing = config["processing"]["spacing"]
    bounds = transform_bounds(CRS.from_epsg(4326), crs, *config["study_area"]["processing_bbox"],
                              densify_pts=21)
    transform, width, height = snapped_grid(bounds, spacing)
    return {"driver": "GTiff", "dtype": "float32", "count": 1, "crs": crs,
            "transform": transform, "width": width, "height": height, "nodata": np.nan,
            "compress": "deflate", "tiled": True}


def warp_to_grid(path, profile, resampling=Resampling.bilinear, src_nodata=None):
    """
    Read band 1 of a raster resampled onto the grid in profile, matching
    pixels by map coordinates. Pixels without source data are NaN.
    """
    with rasterio.open(path) as src:
        nodata = src.nodata if src_nodata is None else src_nodata
        with WarpedVRT(src, crs=profile["crs"], transform=profile["transform"],
                       width=profile["width"], height=profile["height"],
                       resampling=resampling, src_nodata=nodata, nodata=np.nan,
                       dtype="float32") as vrt:
            return vrt.read(1)


def write_grid_raster(array, profile, path, dtype="float32", nodata=np.nan):
    """Write a single-band array on the analysis grid."""
    import os
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    out = dict(profile, dtype=dtype, nodata=nodata)
    with rasterio.open(path, "w", **out) as dst:
        dst.write(array.astype(dtype), 1)
    return path
