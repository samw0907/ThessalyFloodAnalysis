# src/pipeline/methods.py
"""
Flood mapping for one image pair: every method is computed from the same
aligned images and masks, and scored identically against the pair's
Copernicus EMS references.

Reference-free methods (no reference or training data used):
  unspider_vv / unspider_vh   UN-SPIDER Recommended Practice: smoothed
                              post / pre ratio of dB images > 1.25.
  unspider_vv_settle          unspider_vv with radar detections in dense
                              settlements removed (the main method; flooding
                              in towns is inferred from terrain by FLEXTH).
  otsu_change                 unsupervised Otsu threshold on the VV+VH
                              backscatter decrease.
  otsu_post_vv / otsu_post_vh unsupervised Otsu threshold on the post-event
                              image alone (water darker than the threshold).
  gfm                         Copernicus Global Flood Monitoring ensemble
                              flood extent (downloaded and scored as delivered).
Supervised calibration (an upper bound, needs reference data):
  calibrated                  the main method with its ratio threshold tuned
                              to maximise IoU against the references.

All computed methods share the masks (permanent water, steep slopes, no
SAR data) and the minimum mapping unit, so differences come from the
classification rule. Circular windows follow QGIS/GRASS r.neighbors:
size in cells, radius = size // 2.
"""
import json
import os
from datetime import datetime, timedelta

import numpy as np
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.features import rasterize
from scipy import ndimage

from src.pipeline.change import (decrease_metric, exclusion_mask, load_aligned_pair, min_mapping_pixels,
                                 otsu_threshold, pair_dir, remove_small_patches)
from src.pipeline.grid import analysis_grid, warp_to_grid, write_grid_raster
from src.pipeline.validate import flood_trace_share, load_pair_references, score, signal_separation

GFM_STAC = "https://stac.eodc.eu/api/v1/search"


# --- building blocks ---------------------------------------------------------

def circular_kernel(size):
    """Circular window of an odd size in cells: cells within size // 2 of the centre (as GRASS r.neighbors -c)."""
    r = size // 2
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    return (yy ** 2 + xx ** 2) <= r ** 2


def circular_mean(values, size):
    """Mean over a circular window, ignoring NaN; NaN where the input is NaN."""
    kernel = circular_kernel(size).astype(np.float64)
    ok = np.isfinite(values)
    num = ndimage.convolve(np.where(ok, values, 0.0).astype(np.float64), kernel, mode="constant")
    den = ndimage.convolve(ok.astype(np.float64), kernel, mode="constant")
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    return np.where(ok, out, np.nan).astype(np.float32)


def unspider_ratio(pre_db, post_db, window):
    """
    UN-SPIDER change ratio: smoothed post / smoothed pre (dB). For negative dB
    values a ratio above 1 means the pixel became darker. Pixels with a
    pre-event value of 0 dB or above are NaN (there the ratio does not mean
    a decrease).
    """
    pre, post = circular_mean(pre_db, window), circular_mean(post_db, window)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(pre < 0, post / pre, np.nan).astype(np.float32)


def finalise(raw, excluded, min_px):
    """Apply the shared masks and the minimum mapping unit to a raw flood mask."""
    return remove_small_patches(np.asarray(raw, bool) & ~excluded, min_px)


def building_density_mask(touched, window, min_share):
    """Cells where at least min_share of the cells in a circular window touch a building."""
    kernel = circular_kernel(window).astype(np.float32)
    share = ndimage.convolve(touched.astype(np.float32), kernel, mode="constant") / kernel.sum()
    return share >= min_share


def buildings_touched(config, profile):
    """Grid cells touched by any building footprint."""
    from src.pipeline.exposure import load_buildings
    b = load_buildings(config, profile["crs"])
    return rasterize(((g, 1) for g in b.geometry), out_shape=(profile["height"], profile["width"]),
                     transform=profile["transform"], all_touched=True, dtype="uint8").astype(bool)


def settlement_mask(config, profile):
    """Dense built-up areas (radar detections not trusted), cached as a GeoTIFF."""
    path = config["buildings"]["settlement_mask"]
    if os.path.exists(path):
        with rasterio.open(path) as src:
            return src.read(1).astype(bool)
    m = config["method"]
    mask = building_density_mask(buildings_touched(config, profile), m["settlement_window"],
                                 m["settlement_min_share"])
    write_grid_raster(mask, profile, path, dtype="uint8", nodata=None)
    return mask


def calibration_ratios(spec):
    """Candidate thresholds from [start, stop, step], inclusive of stop."""
    start, stop, step = spec
    return np.round(np.arange(start, stop + step / 2, step), 3)


def calibration_sweep(ratio, excluded, min_px, refs, pixel_ha, ratios):
    """Pooled scores of the ratio rule for each candidate threshold; returns (best threshold, rows)."""
    rows = []
    for t in ratios:
        _, pooled = score(finalise(ratio > t, excluded, min_px), refs, pixel_ha)
        rows.append({"ratio": float(t), **{k: pooled[k] for k in ("iou", "precision", "recall")}})
    return max(rows, key=lambda r: r["iou"])["ratio"], rows


# --- GFM ------------------------------------------------------------------------

def download_gfm(config, pair, window_min=30):
    """GFM ensemble flood-extent tiles for the pair's post-event pass, saved under data/external/gfm/<pair>/."""
    t = datetime.fromisoformat(pair["post_time"])
    span = "/".join((t + timedelta(minutes=d)).strftime("%Y-%m-%dT%H:%M:%SZ") for d in (-window_min, window_min))
    r = requests.get(GFM_STAC, params={"collections": "GFM", "datetime": span, "limit": 100,
                                       "bbox": ",".join(map(str, config["study_area"]["processing_bbox"]))},
                     timeout=60)
    r.raise_for_status()
    items = r.json().get("features", [])
    out_dir = os.path.join(config["paths"]["external"], "gfm", pair["name"])
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for it in items:
        href = it["assets"]["ensemble_flood_extent"]["href"]
        path = os.path.join(out_dir, os.path.basename(href))
        if not os.path.exists(path):
            with requests.get(href, timeout=120) as resp:
                resp.raise_for_status()
                with open(path + ".part", "wb") as f:
                    f.write(resp.content)
            os.replace(path + ".part", path)
        paths.append(path)
    with open(os.path.join(out_dir, "items.json"), "w", encoding="utf-8") as f:
        json.dump([{"id": it["id"], "datetime": it["properties"]["datetime"],
                    "version": it["properties"].get("processing:version")} for it in items], f, indent=2)
    return paths


def combine_gfm(tiles):
    """Combine GFM tiles on the analysis grid (1 flood, 0 dry, NaN no data): flooded if any tile says flood."""
    stack = np.stack(tiles)
    return (stack == 1).any(axis=0), np.isfinite(stack).any(axis=0)


def load_gfm(paths, profile):
    tiles = [warp_to_grid(p, profile, resampling=Resampling.nearest) for p in paths]
    if not tiles:
        empty = np.zeros((profile["height"], profile["width"]), bool)
        return empty, empty
    return combine_gfm(tiles)


# --- per-pair run ---------------------------------------------------------------

def run_pair(config, pair):
    """
    Map and score every method for one pair. Writes, under
    paths.analysis/<pair>/: sar_valid.tif, decrease_db.tif and
    methods/<method>/flood.tif; and data/validation/validation_<pair>.json.
    Returns comparison rows (one per method and reference, plus pooled).
    """
    profile = analysis_grid(config)
    m = config["method"]
    base = pair_dir(config, pair)
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000
    min_px = min_mapping_pixels(config)

    bands = load_aligned_pair(config, pair, profile)
    valid = np.logical_and.reduce([np.isfinite(a) for a in bands.values()])
    excluded, parts = exclusion_mask(config, profile, valid)
    settle = settlement_mask(config, profile)
    change_vv = bands["post_VV"] - bands["pre_VV"]
    decrease = decrease_metric(change_vv, bands["post_VH"] - bands["pre_VH"])
    write_grid_raster(valid, profile, os.path.join(base, "sar_valid.tif"), dtype="uint8", nodata=None)
    write_grid_raster(decrease, profile, os.path.join(base, "decrease_db.tif"))

    maps, params, ratios = {}, {}, {}
    for pol in config["processing"]["polarizations"]:
        key = pol.lower()
        ratios[key] = unspider_ratio(bands[f"pre_{pol}"], bands[f"post_{pol}"], m["smoothing_window"])
        maps[f"unspider_{key}"] = finalise(ratios[key] > m["unspider_ratio"], excluded, min_px)
        params[f"unspider_{key}"] = {"ratio": m["unspider_ratio"], "smoothing_window": m["smoothing_window"]}
        post = bands[f"post_{pol}"]
        t = otsu_threshold(post[~excluded])
        maps[f"otsu_post_{key}"] = finalise(post < t, excluded, min_px)
        params[f"otsu_post_{key}"] = {"threshold_db": round(t, 2)}
    del bands
    maps["unspider_vv_settle"] = finalise(ratios["vv"] > m["unspider_ratio"], excluded | settle, min_px)
    params["unspider_vv_settle"] = {**params["unspider_vv"], "settlement_window": m["settlement_window"],
                                    "settlement_min_share": m["settlement_min_share"]}
    t = otsu_threshold(decrease[~excluded])
    maps["otsu_change"] = finalise(decrease >= t, excluded, min_px)
    params["otsu_change"] = {"threshold_db": round(t, 2)}
    gfm, gfm_seen = load_gfm(download_gfm(config, pair), profile)
    maps["gfm"] = gfm.astype(np.uint8)
    params["gfm"] = {"observed_share_of_sar_valid": round(float((gfm_seen & valid).sum() / valid.sum()), 3)}

    refs = load_pair_references(config, pair, profile, valid)
    t_cal, sweep = calibration_sweep(ratios["vv"], excluded | settle, min_px, refs, pixel_ha,
                                     calibration_ratios(m["calibration_ratios"]))
    maps["calibrated"] = finalise(ratios["vv"] > t_cal, excluded | settle, min_px)
    params["calibrated"] = {"ratio": t_cal}

    results, rows = {}, []
    independent = all(r["meta"]["independent"] for r in refs)
    for name, mask in maps.items():
        write_grid_raster(mask, profile, os.path.join(base, "methods", name, "flood.tif"), dtype="uint8", nodata=None)
        per_ref, pooled = score(mask, refs, pixel_ha)
        results[name] = {"params": params[name], "flooded_ha": round(float(mask.sum()) * pixel_ha, 1),
                         "pooled": pooled, "per_reference": per_ref,
                         "false_positives_on_flood_trace": flood_trace_share(mask, refs, pixel_ha)}
        for ref_name, s in list(per_ref.items()) + [("pooled", pooled)]:
            rows.append({"pair": pair["name"], "method": name, "reference": ref_name, "independent": independent,
                         **{k: s[k] for k in ("iou", "precision", "recall", "f1")}})
        print(f"[{pair['name']}] {name:18s} IoU {pooled['iou']:.3f} P {pooled['precision']:.3f} "
              f"R {pooled['recall']:.3f}  {params[name]}", flush=True)

    summary = {"pair": pair["name"], "label": pair.get("label"), "pre": pair["pre"], "post": pair["post"],
               "post_time": pair.get("post_time"), "track": pair["track"], "main_method": m["main"],
               "references_independent": independent,
               "note": None if independent else
               "Reference derived from the same Sentinel-1 acquisition: consistency check, not independent validation.",
               "sar_coverage_of_grid": round(float(valid.mean()), 4),
               "excluded_ha": {k: round(float(v.sum()) * pixel_ha, 1) for k, v in parts.items()},
               "references": {r["spec"]["name"]: r["meta"] for r in refs},
               "methods": results, "calibration_sweep": sweep,
               "signal_separation": signal_separation(change_vv, refs, excluded)}
    os.makedirs(os.path.join("data", "validation"), exist_ok=True)
    with open(os.path.join("data", "validation", f"validation_{pair['name']}.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return rows
