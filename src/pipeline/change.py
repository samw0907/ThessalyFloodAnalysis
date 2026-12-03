# src/pipeline/change.py
"""
Shared inputs for flood mapping: locate and align a pair's Sentinel-1
images on the analysis grid, build the exclusion masks, and the small
helpers used by every method (change measure, Otsu threshold, minimum
mapping unit, vectorising).
"""
import os

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import shapes, sieve
from rasterio.warp import reproject
from shapely.geometry import shape

from src.pipeline.grid import warp_to_grid


def find_rtc_file(rtc_dir, date_str, polarisation):
    """
    Path of the gamma0 RTC GeoTIFF for a date ('YYYY-MM-DD' or 'YYYYMMDD')
    and polarisation in rtc_dir. Raises FileNotFoundError if absent.
    """
    date_compact = date_str.replace("-", "")[:8]
    matches = sorted(f for f in os.listdir(rtc_dir)
                     if date_compact in f and polarisation in f and f.endswith(".tif") and "gamma0-rtc" in f)
    if not matches:
        raise FileNotFoundError(f"No RTC file found for {date_str} {polarisation} in {rtc_dir}")
    return os.path.join(rtc_dir, matches[0])


def load_aligned_pair(config, pair, profile):
    """
    Pre- and post-event VV/VH (dB) for a pair, all resampled by map
    coordinates onto the analysis grid. Returns dict pre_VV, post_VV, ...
    """
    rtc_dir = config["paths"]["rtc_output"]
    return {f"{role}_{pol}": warp_to_grid(find_rtc_file(rtc_dir, pair[role], pol), profile)
            for role in ("pre", "post") for pol in config["processing"]["polarizations"]}


def decrease_metric(change_vv, change_vh):
    """
    Backscatter decrease (dB): sqrt(min(dVV,0)^2 + min(dVH,0)^2), with
    dX = post - pre. Only decreases count, since calm water darkens the image.
    """
    return np.sqrt(np.minimum(change_vv, 0.0) ** 2 + np.minimum(change_vh, 0.0) ** 2)


def otsu_threshold(values, bins=512, max_value=30.0):
    """
    Otsu's threshold on a 1-D sample: the value maximising between-class
    variance. Unsupervised: it uses no reference data.
    """
    values = values[np.isfinite(values) & (values < max_value)]
    hist, edges = np.histogram(values, bins=bins)
    centres = (edges[:-1] + edges[1:]) / 2
    w = np.cumsum(hist)
    mu = np.cumsum(hist * centres)
    between = (mu[-1] * w / w[-1] - mu) ** 2 / (w * (w[-1] - w) + 1e-12)
    return float(centres[np.nanargmax(between)])


def remove_small_patches(mask, min_pixels):
    """Remove 4-connected patches (of either value) smaller than min_pixels (GDAL sieve)."""
    return sieve(mask.astype(np.uint8), size=min_pixels, connectivity=4)


def min_mapping_pixels(config):
    """Number of pixels in the minimum mapping unit (0.5 ha = 12 px at 20 m)."""
    return int(config["method"]["min_patch_ha"] / (config["processing"]["spacing"] ** 2 / 10000))


def load_jrc_water_mask(jrc_path, target_profile, occurrence_threshold=75):
    """Permanent water where JRC Global Surface Water occurrence >= threshold, on the target grid."""
    occurrence = np.zeros((target_profile["height"], target_profile["width"]), dtype=np.uint8)
    with rasterio.open(jrc_path) as src:
        reproject(source=rasterio.band(src, 1), destination=occurrence,
                  src_transform=src.transform, src_crs=src.crs,
                  dst_transform=target_profile["transform"], dst_crs=target_profile["crs"],
                  resampling=Resampling.nearest)
    return occurrence >= occurrence_threshold


def exclusion_mask(config, profile, valid):
    """
    Pixels that cannot be classified as flood: permanent water, steep
    terrain, or no SAR data. Returns (excluded, parts) for reporting.
    """
    from src.pipeline.terrain import load_slope_mask
    pw = load_jrc_water_mask(config["paths"]["jrc_water"], profile,
                             config["permanent_water"]["jrc_occurrence_threshold"])
    steep = load_slope_mask(config, profile)
    return pw | steep | ~valid, {"permanent_water": pw, "steep": steep, "no_data": ~valid}


def pair_dir(config, pair):
    return os.path.join(config["paths"]["analysis"], pair["name"])


def vectorise_mask(mask, profile):
    """Polygons of mask == 1 with area in hectares."""
    geoms = [shape(g) for g, v in shapes(mask.astype(np.uint8), mask=mask.astype(bool),
                                         transform=profile["transform"]) if v == 1]
    gdf = gpd.GeoDataFrame(geometry=geoms, crs=profile["crs"])
    gdf["area_ha"] = gdf.geometry.area / 10000
    return gdf
