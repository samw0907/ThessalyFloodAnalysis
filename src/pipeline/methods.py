# src/pipeline/methods.py
"""
Alternative flood-mapping methods, run side by side on the same pairs and
scored against the same references.

Reference-free methods (fixed or unsupervised thresholds; no reference data used):
  unspider_<pol>   UN-SPIDER Recommended Practice: smoothed after/before
                   ratio of dB images > 1.25 (change detection).
  unspider_vv_settle  As unspider_vv, with SAR detections in dense
                   settlements removed (the project's main extent; town
                   flooding is instead inferred from terrain by FLEXTH).
  otsu_post_<pol>  Otsu threshold on the post-event image alone: water is
                   darker than the threshold (single image, no pre-event).
  otsu_change      Otsu threshold on the VV+VH decrease metric (the
                   project's original method; computed in change.py).
  gfm              Copernicus Global Flood Monitoring ensemble flood extent
                   (downloaded, not computed here).
Supervised calibration (upper bound, not usable without reference data):
  calibrated       Best-fit threshold on the decrease metric, chosen by
                   maximising IoU against the references (a ceiling).

All methods computed here share the project masks (permanent water, steep
slopes, SAR no-data) and the 0.5 ha minimum mapping unit, so differences
come from the classification rule. GFM is scored as delivered.
"""
import json
import os

import numpy as np
from scipy import ndimage

UNSPIDER_RATIO = 1.25
UNSPIDER_SMOOTH_RADIUS_M = 50.0


def circular_mean(values, radius_px):
    """Mean over a circular window, ignoring NaN; NaN where the input is NaN."""
    r = int(np.floor(radius_px))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    kernel = (np.hypot(yy, xx) <= radius_px).astype(np.float64)
    ok = np.isfinite(values)
    num = ndimage.convolve(np.where(ok, values, 0.0).astype(np.float64), kernel, mode="constant")
    den = ndimage.convolve(ok.astype(np.float64), kernel, mode="constant")
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    return np.where(ok, out, np.nan).astype(np.float32)


def unspider_flood(pre_db, post_db, ratio=UNSPIDER_RATIO, smooth_radius_px=2.5):
    """
    UN-SPIDER change rule: both dB images are smoothed, the post image is
    divided by the pre image, and pixels with a ratio above `ratio` are
    flooded. With negative dB values a ratio > 1.25 means the post value is
    at least 25 % more negative (darker). Pixels with a pre-event value of
    0 dB or above are not classified, since the ratio there no longer means
    a decrease.
    """
    pre = circular_mean(pre_db, smooth_radius_px)
    post = circular_mean(post_db, smooth_radius_px)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = post / pre
    return np.isfinite(r) & (pre < 0) & (r > ratio)


def post_otsu_flood(post_db, excluded):
    """Single-image rule: water where the post-event dB is below Otsu's threshold."""
    from src.pipeline.change import otsu_threshold
    t = otsu_threshold(post_db[~excluded & np.isfinite(post_db)])
    return np.isfinite(post_db) & (post_db < t), t


def finalise(raw, excluded, min_px):
    """Apply the shared masks and the minimum mapping unit to a raw flood mask."""
    from src.pipeline.change import remove_small_patches
    mask = (raw.astype(bool) & ~excluded).astype(np.uint8)
    return remove_small_patches(mask, min_px)


def building_density_mask(touched, radius_px, min_share):
    """Cells where at least min_share of the cells within radius_px touch a building."""
    r = int(np.floor(radius_px))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    kernel = (np.hypot(yy, xx) <= radius_px).astype(np.float32)
    share = ndimage.convolve(touched.astype(np.float32), kernel, mode="constant") / kernel.sum()
    return share >= min_share


def settlement_mask(config, profile):
    """
    Dense built-up areas on the analysis grid (see config buildings.settlement_*),
    cached as a GeoTIFF. Radar detections there are not trusted.
    """
    import rasterio
    from rasterio.features import rasterize

    from src.pipeline.exposure import load_buildings
    from src.pipeline.grid import write_grid_raster

    path = config["buildings"]["settlement_mask"]
    if os.path.exists(path):
        with rasterio.open(path) as src:
            return src.read(1).astype(bool)
    b = load_buildings(config, profile["crs"])
    touched = rasterize(((g, 1) for g in b.geometry), out_shape=(profile["height"], profile["width"]),
                        transform=profile["transform"], all_touched=True, dtype="uint8")
    radius_px = config["buildings"]["settlement_radius_m"] / config["processing"]["spacing"]
    mask = building_density_mask(touched, radius_px, config["buildings"]["settlement_min_share"])
    write_grid_raster(mask, profile, path, dtype="uint8", nodata=None)
    return mask


# --- GFM --------------------------------------------------------------------

GFM_STAC = "https://stac.eodc.eu/api/v1/search"


def gfm_items(bbox, start, end):
    """GFM STAC items intersecting bbox between start and end (ISO times)."""
    import requests
    r = requests.get(GFM_STAC, params={"collections": "GFM", "bbox": ",".join(map(str, bbox)),
                                       "datetime": f"{start}/{end}", "limit": 100}, timeout=60)
    r.raise_for_status()
    return r.json().get("features", [])


def download_gfm(config, pair, window_min=30):
    """
    Download the GFM ensemble flood extent tiles for a pair's post-event
    pass (items within +/- window_min of post_time) to
    data/external/gfm/<pair>/. Returns the local paths.
    """
    from datetime import datetime, timedelta

    import requests

    t = datetime.fromisoformat(pair["post_time"])
    start = (t - timedelta(minutes=window_min)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (t + timedelta(minutes=window_min)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = gfm_items(config["study_area"]["processing_bbox"], start, end)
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
                    "version": it["properties"].get("processing:version"),
                    "members": it["properties"].get("flood_members")} for it in items], f, indent=2)
    return paths


def combine_gfm(tiles):
    """
    Combine GFM tiles already on the analysis grid (values 1 flood, 0 not
    flooded, NaN no data). Returns (flood, observed): flooded if any tile
    says flood; observed where any tile has data.
    """
    stack = np.stack(tiles)
    observed = np.isfinite(stack).any(axis=0)
    flood = (stack == 1).any(axis=0)
    return flood, observed


def load_gfm(paths, profile):
    """GFM ensemble flood extent on the analysis grid (nearest neighbour)."""
    from rasterio.enums import Resampling

    from src.pipeline.grid import warp_to_grid
    tiles = [warp_to_grid(p, profile, resampling=Resampling.nearest) for p in paths]
    if not tiles:
        shape_ = (profile["height"], profile["width"])
        return np.zeros(shape_, bool), np.zeros(shape_, bool)
    return combine_gfm(tiles)


# --- runner -------------------------------------------------------------------

def run_pair_methods(config, pair):
    """
    Run every method for one pair, write each mask to
    paths.analysis/<pair>/methods/<method>/flood.tif with a scores.json,
    and return a list of score rows.
    """
    import rasterio

    from src.pipeline.change import load_aligned_pair, min_mapping_pixels, pair_dir
    from src.pipeline.grid import analysis_grid, write_grid_raster
    from src.pipeline.validate import flood_trace_share, load_pair_references, score

    profile = analysis_grid(config)
    base = pair_dir(config, pair)
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000
    min_px = min_mapping_pixels(config)

    def read(name):
        with rasterio.open(os.path.join(base, name)) as src:
            return src.read(1)

    metric = read("metric.tif")
    valid = np.isfinite(metric)
    excluded = read("excluded.tif").astype(bool)
    bands = load_aligned_pair(config, pair, profile)
    radius_px = UNSPIDER_SMOOTH_RADIUS_M / config["processing"]["spacing"]

    settle = settlement_mask(config, profile)
    masks, params = {}, {}
    for pol in config["processing"]["polarizations"]:
        pre, post = bands[f"pre_{pol}"], bands[f"post_{pol}"]
        masks[f"unspider_{pol.lower()}"] = finalise(unspider_flood(pre, post, smooth_radius_px=radius_px),
                                                     excluded, min_px)
        params[f"unspider_{pol.lower()}"] = {"ratio": UNSPIDER_RATIO, "smooth_radius_m": UNSPIDER_SMOOTH_RADIUS_M}
        if pol == "VV":
            masks["unspider_vv_settle"] = finalise(unspider_flood(pre, post, smooth_radius_px=radius_px),
                                                   excluded | settle, min_px)
            params["unspider_vv_settle"] = {**params["unspider_vv"],
                                            "settlement_radius_m": config["buildings"]["settlement_radius_m"],
                                            "settlement_min_share": config["buildings"]["settlement_min_share"]}
        raw, t = post_otsu_flood(post, excluded)
        masks[f"otsu_post_{pol.lower()}"] = finalise(raw, excluded, min_px)
        params[f"otsu_post_{pol.lower()}"] = {"threshold_db": round(t, 2)}
    del bands
    with open(os.path.join(base, "change_summary.json"), encoding="utf-8") as f:
        masks["otsu_change"] = read("flood_otsu.tif")
        params["otsu_change"] = {"threshold_db": json.load(f)["otsu_threshold_db"]}
    gfm, gfm_observed = load_gfm(download_gfm(config, pair), profile)
    masks["gfm"] = gfm.astype(np.uint8)
    params["gfm"] = {"observed_share_of_sar_valid": round(float((gfm_observed & valid).sum() / valid.sum()), 3)}
    with open(os.path.join("data", "validation", f"validation_{pair['name']}.json"), encoding="utf-8") as f:
        masks["calibrated"] = read("flood_calibrated.tif")
        params["calibrated"] = {"threshold_db": json.load(f)["calibrated_best_case"]["threshold_db"]}

    refs = load_pair_references(config, pair, profile, valid)
    rows = []
    for name, mask in masks.items():
        out_dir = os.path.join(base, "methods", name)
        write_grid_raster(mask, profile, os.path.join(out_dir, "flood.tif"), dtype="uint8", nodata=None)
        per_ref, pooled = score(mask, refs, pixel_ha)
        result = {"pair": pair["name"], "method": name, "params": params[name],
                  "flooded_ha_full_bbox": round(float(mask.sum()) * pixel_ha, 1),
                  "pooled": pooled, "per_reference": per_ref,
                  "false_positives_on_flood_trace": flood_trace_share(mask, refs, pixel_ha)}
        with open(os.path.join(out_dir, "scores.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        for ref_name, m in list(per_ref.items()) + [("pooled", pooled)]:
            rows.append({"pair": pair["name"], "method": name, "reference": ref_name,
                         "independent": all(r["meta"]["independent"] for r in refs),
                         **{k: m[k] for k in ("iou", "precision", "recall", "f1")}})
        print(f"[{pair['name']}] {name:14s} IoU {pooled['iou']:.3f} P {pooled['precision']:.3f} "
              f"R {pooled['recall']:.3f}  {params[name]}")
    return rows
