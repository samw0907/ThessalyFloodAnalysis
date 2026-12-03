# src/pipeline/terrain.py
"""
Steep-slope mask on the analysis grid from the SRTM 1-arc-second tiles that
SNAP downloads for terrain correction (cached as .hgt.zip files).
"""
import glob
import math
import os

import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.merge import merge
from scipy.ndimage import gaussian_filter


def compute_slope_degrees(dem, pixel_size_m, smooth_sigma=2.0):
    """
    Slope (degrees) of a projected DEM. The DEM is Gaussian-smoothed first
    (sigma in pixels) because SRTM noise inflates slopes on flat ground.
    """
    valid = np.isfinite(dem)
    filled = np.where(valid, dem, 0.0).astype(np.float64)
    if smooth_sigma > 0:
        filled = gaussian_filter(filled, sigma=smooth_sigma)
    dy, dx = np.gradient(filled, pixel_size_m, pixel_size_m)
    slope = np.degrees(np.arctan(np.hypot(dx, dy)))
    slope[~valid] = np.nan
    return slope


def srtm_tiles(srtm_dir, bbox):
    """Cached SRTM zip paths covering a lon/lat bbox (northern/eastern hemisphere)."""
    lon0, lat0, lon1, lat1 = bbox
    names = [f"N{lat:02d}E{lon:03d}" for lat in range(math.floor(lat0), math.floor(lat1) + 1)
             for lon in range(math.floor(lon0), math.floor(lon1) + 1)]
    paths = [p for n in names for p in glob.glob(os.path.join(srtm_dir, f"{n}*.hgt.zip"))]
    if not paths:
        raise FileNotFoundError(f"No SRTM tiles for {names} in {srtm_dir}")
    return paths


def build_slope_mask(config):
    """Write the steep-slope mask (1 = slope > threshold or no DEM) on the analysis grid."""
    from src.pipeline.grid import analysis_grid, warp_to_grid, write_grid_raster

    profile = analysis_grid(config)
    paths = srtm_tiles(config["terrain"]["srtm_dir"], config["study_area"]["processing_bbox"])
    datasets = [rasterio.open(f"zip://{p}!{os.path.basename(p).split('.')[0]}.hgt") for p in paths]
    try:
        mosaic, transform = merge(datasets)
        meta = dict(datasets[0].meta, driver="GTiff", transform=transform,
                    width=mosaic.shape[2], height=mosaic.shape[1])
    finally:
        for ds in datasets:
            ds.close()
    with MemoryFile() as mem:
        with mem.open(**meta) as dst:
            dst.write(mosaic)
        dem = warp_to_grid(mem.name, profile)
    slope = compute_slope_degrees(dem, config["processing"]["spacing"])
    steep = ~(slope <= config["terrain"]["slope_threshold_deg"])      # NaN (no DEM) counts as steep
    write_grid_raster(steep, profile, config["terrain"]["slope_mask"], dtype="uint8", nodata=None)
    print(f"  slope mask: {steep.mean():.1%} of the grid steeper than {config['terrain']['slope_threshold_deg']} deg")
    return steep


def load_slope_mask(config, profile):
    """The steep-slope mask on the analysis grid (True = exclude); built on first use."""
    from src.pipeline.grid import warp_to_grid
    from rasterio.enums import Resampling

    path = config["terrain"]["slope_mask"]
    if not os.path.exists(path):
        return build_slope_mask(config)
    return warp_to_grid(path, profile, resampling=Resampling.nearest, src_nodata=255) == 1
