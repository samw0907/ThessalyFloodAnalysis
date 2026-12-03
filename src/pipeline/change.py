# src/pipeline/change.py
"""
Per-pair SAR change detection and operational (reference-free) flood
classification.

For each pre/post pair, the VV and VH gamma0 RTC images (dB) of both passes
are resampled onto the common analysis grid, differenced (post - pre), and
combined into a decrease-only change metric. Pixels are classified as
flooded where the metric exceeds an Otsu threshold computed over the whole
processing bbox (no reference data used), excluding permanent water (JRC),
steep terrain and no-data, then sieved to a 0.5 ha minimum mapping unit.
"""
import json
import os

import numpy as np
import geopandas as gpd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import shapes, sieve
from rasterio.warp import reproject
from shapely.geometry import shape

from src.pipeline.composite import find_rtc_file
from src.pipeline.grid import analysis_grid, warp_to_grid, write_grid_raster
from src.utils.config import load_config


def compute_log_ratio(pre, post):
    """Change in dB (log ratio): post - pre. Negative = backscatter decrease."""
    return post - pre


def detection_metric(change_vv, change_vh, mode="directional_decrease"):
    """
    Per-pixel change metric that is thresholded to detect flooding.

    directional_decrease (default): sqrt(min(dVV,0)^2 + min(dVH,0)^2).
        Only decreases contribute. Calm open water is a specular reflector,
        so backscatter falls sharply; increases (crop growth, rain-roughened
        soil, double-bounce) are ignored.
    vv_only: max(-dVV, 0).
    pol_ratio: dVH - dVV (VV falls more than VH over open water).
    combined_magnitude: sqrt(dVV^2 + dVH^2), any change regardless of sign.
    """
    if mode == "directional_decrease":
        return np.sqrt(np.minimum(change_vv, 0.0) ** 2 + np.minimum(change_vh, 0.0) ** 2)
    if mode == "vv_only":
        return np.maximum(-change_vv, 0.0)
    if mode == "pol_ratio":
        return change_vh - change_vv
    if mode == "combined_magnitude":
        return np.sqrt(change_vv ** 2 + change_vh ** 2)
    raise ValueError(f"Unknown detection mode: {mode}")


def apply_flood_mask(change_vv, change_vh, threshold_db,
                     permanent_water_mask=None, steep_mask=None,
                     mode="directional_decrease"):
    """
    Binary flood mask (1 = flooded) from VV/VH change: metric >= threshold,
    not permanent water, not steep terrain, not NaN.
    """
    metric = detection_metric(change_vv, change_vh, mode)
    flood_mask = (metric >= threshold_db).astype(np.uint8)
    if permanent_water_mask is not None:
        flood_mask[permanent_water_mask == 1] = 0
    if steep_mask is not None:
        flood_mask[steep_mask] = 0
    flood_mask[np.isnan(metric)] = 0
    return flood_mask


def remove_small_patches(mask, min_pixels):
    """Remove 4-connected patches smaller than min_pixels (GDAL sieve)."""
    return sieve(mask.astype(np.uint8), size=min_pixels, connectivity=4)


def classify(metric, threshold, excluded, min_pixels):
    """Flood mask from a precomputed metric: metric >= threshold outside excluded, sieved."""
    mask = ((metric >= threshold) & ~excluded).astype(np.uint8)
    return remove_small_patches(mask, min_pixels)


def otsu_threshold(values, bins=512, max_value=30.0):
    """
    Otsu's threshold on a 1-D sample: the value maximising between-class
    variance. Uses no reference data, so it is what an analyst could set
    operationally before any validation product exists.
    """
    values = values[np.isfinite(values) & (values < max_value)]
    hist, edges = np.histogram(values, bins=bins)
    centres = (edges[:-1] + edges[1:]) / 2
    w = np.cumsum(hist)
    mu = np.cumsum(hist * centres)
    between = (mu[-1] * w / w[-1] - mu) ** 2 / (w * (w[-1] - w) + 1e-12)
    return float(centres[np.nanargmax(between)])


def min_mapping_pixels(config, min_area_ha=0.5):
    """Number of pixels in the minimum mapping unit (0.5 ha = 12 px at 20 m)."""
    pixel_area_ha = config["processing"]["spacing"] ** 2 / 10000
    return int(min_area_ha / pixel_area_ha)


def load_jrc_water_mask(jrc_path, target_profile, occurrence_threshold=75):
    """
    Permanent water (1) where JRC Global Surface Water occurrence >= threshold,
    on the target grid (nearest neighbour). None if the file is missing.
    """
    if not os.path.exists(jrc_path):
        print(f"  WARNING: JRC water mask not found at {jrc_path}; skipping permanent water masking")
        return None
    occurrence = np.zeros((target_profile["height"], target_profile["width"]), dtype=np.uint8)
    with rasterio.open(jrc_path) as src:
        reproject(source=rasterio.band(src, 1), destination=occurrence,
                  src_transform=src.transform, src_crs=src.crs,
                  dst_transform=target_profile["transform"], dst_crs=target_profile["crs"],
                  resampling=Resampling.nearest)
    return (occurrence >= occurrence_threshold).astype(np.uint8)


def load_aligned_pair(config, pair, profile):
    """
    Pre- and post-event VV/VH (dB) for a pair, all resampled by map
    coordinates onto the analysis grid. Returns dict pre_VV, post_VV, ...
    """
    rtc_dir = config["paths"]["rtc_output"]
    out = {}
    for role in ("pre", "post"):
        for pol in config["processing"]["polarizations"]:
            path = find_rtc_file(rtc_dir, pair[role], pol)
            out[f"{role}_{pol}"] = warp_to_grid(path, profile)
    return out


def exclusion_mask(config, profile, valid):
    """
    Boolean mask of pixels that cannot be classified as flood: permanent
    water, steep terrain, or no SAR data. Returns (excluded, parts) where
    parts holds the individual masks for reporting.
    """
    pw = load_jrc_water_mask(config["paths"]["jrc_water"], profile,
                             config["permanent_water"]["jrc_occurrence_threshold"])
    pw = np.zeros_like(valid) if pw is None else pw.astype(bool)
    steep = np.zeros_like(valid)
    slope_path = config.get("terrain", {}).get("slope_mask")
    if slope_path and os.path.exists(slope_path):
        from src.pipeline.terrain import load_slope_mask
        steep = load_slope_mask(config, profile["transform"], (profile["height"], profile["width"]))
    else:
        print("  WARNING: slope mask not found; run scripts/prepare_terrain.py")
    excluded = pw | steep | ~valid
    return excluded, {"permanent_water": pw, "steep": steep, "no_data": ~valid}


def pair_dir(config, pair):
    return os.path.join(config["paths"]["analysis"], pair["name"])


def vectorise_mask(mask, profile):
    """Polygons of mask == 1 with area in hectares."""
    geoms = [shape(g) for g, v in shapes(mask.astype(np.uint8), mask=mask.astype(bool),
                                         transform=profile["transform"]) if v == 1]
    gdf = gpd.GeoDataFrame(geometry=geoms, crs=profile["crs"])
    gdf["area_ha"] = gdf.geometry.area / 10000
    return gdf


def run_pair_change_detection(config, pair):
    """
    Change detection and Otsu flood classification for one pair. Writes to
    paths.analysis/<pair name>/: change_VV.tif, change_VH.tif, metric.tif,
    excluded.tif, flood_otsu.tif, flood_otsu.gpkg and change_summary.json.
    """
    out_dir = pair_dir(config, pair)
    os.makedirs(out_dir, exist_ok=True)
    profile = analysis_grid(config)
    mode = config["change_detection"].get("mode", "directional_decrease")
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000

    print(f"[{pair['name']}] loading {pair['pre']} and {pair['post']} (track {pair['track']}) on analysis grid")
    bands = load_aligned_pair(config, pair, profile)
    change_vv = compute_log_ratio(bands["pre_VV"], bands["post_VV"])
    change_vh = compute_log_ratio(bands["pre_VH"], bands["post_VH"])
    del bands
    metric = detection_metric(change_vv, change_vh, mode)
    valid = np.isfinite(metric)
    excluded, parts = exclusion_mask(config, profile, valid)

    t_otsu = otsu_threshold(metric[~excluded])
    flood = classify(metric, t_otsu, excluded, min_mapping_pixels(config))

    write_grid_raster(change_vv, profile, os.path.join(out_dir, "change_VV.tif"))
    write_grid_raster(change_vh, profile, os.path.join(out_dir, "change_VH.tif"))
    write_grid_raster(metric, profile, os.path.join(out_dir, "metric.tif"))
    write_grid_raster(excluded, profile, os.path.join(out_dir, "excluded.tif"), dtype="uint8", nodata=None)
    write_grid_raster(flood, profile, os.path.join(out_dir, "flood_otsu.tif"), dtype="uint8", nodata=None)
    vectorise_mask(flood, profile).to_file(os.path.join(out_dir, "flood_otsu.gpkg"), driver="GPKG")

    summary = {
        "pair": pair["name"], "pre": pair["pre"], "post": pair["post"], "track": pair["track"],
        "detection_mode": mode,
        "otsu_threshold_db": round(t_otsu, 3),
        "flooded_ha": round(float(flood.sum()) * pixel_ha, 1),
        "sar_coverage_of_grid": round(float(valid.mean()), 4),
        "excluded_ha": {k: round(float(v.sum()) * pixel_ha, 1) for k, v in parts.items()},
    }
    with open(os.path.join(out_dir, "change_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"[{pair['name']}] Otsu threshold {summary['otsu_threshold_db']} dB, "
          f"flooded {summary['flooded_ha']:,.0f} ha, SAR coverage {summary['sar_coverage_of_grid']:.1%}")
    return summary


if __name__ == "__main__":
    import sys
    from src.utils.config import get_pair
    cfg = load_config()
    names = sys.argv[1:] or [p["name"] for p in cfg["pairs"]]
    for n in names:
        run_pair_change_detection(cfg, get_pair(cfg, n))
