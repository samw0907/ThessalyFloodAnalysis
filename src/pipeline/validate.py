# src/pipeline/validate.py
"""
Validation of per-pair flood extents against Copernicus EMS delineations.

Each reference product is scored only where it is meaningful: inside its own
area of interest (areaOfInterestA), outside its "Not Analysed" image-footprint
polygons (cloud / no data), and inside the Sentinel-1 footprint. EMS "Flood
trace" features (ground the water has left) are not counted as flood.

Two thresholds are reported:
  - Otsu (operational): computed over the processing bbox with no reference
    data, as written by change.py;
  - calibrated (best case): the threshold maximising pooled IoU against the
    pair's references. It is tuned on the data it is scored against, so it is
    an upper bound, not an independent accuracy estimate.
"""
import json
import os

import numpy as np
import geopandas as gpd
import rasterio
from rasterio.features import rasterize

from src.pipeline.change import (  # noqa: F401  (otsu_threshold re-exported for callers)
    classify, min_mapping_pixels, otsu_threshold, pair_dir, vectorise_mask,
)
from src.pipeline.grid import write_grid_raster
from src.utils.config import ems_layer_path, load_config

# EMS "notation" values that are not standing flood water
NON_WATER_NOTATIONS = {"Flood trace"}
SWEEP = np.round(np.linspace(0.5, 15.0, 30), 3)


def load_reference(path, target_crs):
    """
    Load an EMS flood delineation (observedEventA). Keeps flood polygons and
    drops 'Flood trace' features (debris and wet ground left by receded
    water, not inundation).
    """
    gdf = gpd.read_file(path)
    if "event_type" in gdf.columns:
        gdf = gdf[gdf["event_type"].astype(str).str.contains("Flood", na=False)]
    if "notation" in gdf.columns:
        gdf = gdf[~gdf["notation"].isin(NON_WATER_NOTATIONS)]
    return gdf.to_crs(target_crs).copy()


def load_flood_trace(path, target_crs):
    """The 'Flood trace' features of an EMS observedEventA layer (may be empty)."""
    gdf = gpd.read_file(path)
    if "notation" not in gdf.columns:
        return gdf.iloc[0:0].to_crs(target_crs)
    return gdf[gdf["notation"].isin(NON_WATER_NOTATIONS)].to_crs(target_crs).copy()


def rasterise_geoms(geoms, target_profile):
    """Burn geometries into a uint8 raster on the target grid (1 = inside)."""
    geoms = [g for g in geoms if g is not None and not g.is_empty]
    shape_ = (target_profile["height"], target_profile["width"])
    if not geoms:
        return np.zeros(shape_, dtype=np.uint8)
    return rasterize([(g, 1) for g in geoms], out_shape=shape_,
                     transform=target_profile["transform"], fill=0, dtype=np.uint8)


def evaluation_mask(aoi_path, footprint_path, profile, target_crs):
    """
    Pixels where an EMS product is a meaningful reference: inside its area of
    interest, minus image-footprint polygons whose obj_type starts with
    'Not Analysed' (cloud, no data). Returns (mask, not_analysed_fraction).
    """
    aoi = gpd.read_file(aoi_path).to_crs(target_crs)
    mask = rasterise_geoms(aoi.geometry, profile).astype(bool)
    in_aoi = int(mask.sum())
    if footprint_path:
        fp = gpd.read_file(footprint_path).to_crs(target_crs)
        if "obj_type" in fp.columns:
            na = fp[fp["obj_type"].astype(str).str.startswith("Not Analysed")]
            if len(na):
                mask &= ~rasterise_geoms(na.geometry, profile).astype(bool)
    return mask, (1 - mask.sum() / in_aoi) if in_aoi else 0.0


def compute_metrics(pred, ref, eval_mask=None, pixel_area_ha=0.04):
    """
    Pixel agreement between binary prediction and reference, optionally only
    where eval_mask is True. Returns IoU, precision, recall, F1, counts and
    detected / reference areas (ha).
    """
    if eval_mask is not None:
        pred = pred[eval_mask]
        ref = ref[eval_mask]
    tp = int(np.sum((pred == 1) & (ref == 1)))
    fp = int(np.sum((pred == 1) & (ref == 0)))
    fn = int(np.sum((pred == 0) & (ref == 1)))
    tn = int(np.sum((pred == 0) & (ref == 0)))
    return metrics_from_counts(tp, fp, fn, tn, pixel_area_ha)


def metrics_from_counts(tp, fp, fn, tn, pixel_area_ha=0.04):
    """IoU / precision / recall / F1 and areas from confusion counts."""
    iou = tp / (tp + fp + fn) if (tp + fp + fn) else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "iou": round(iou, 3), "precision": round(precision, 3),
        "recall": round(recall, 3), "f1": round(f1, 3),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "detected_area_ha": round((tp + fp) * pixel_area_ha, 1),
        "reference_area_ha": round((tp + fn) * pixel_area_ha, 1),
    }


def pool_metrics(metric_dicts, pixel_area_ha=0.04):
    """
    Pooled metrics over several references by summing confusion counts.
    Where reference AOIs overlap, the overlap is counted once per reference.
    """
    sums = {k: sum(m[k] for m in metric_dicts) for k in ("tp", "fp", "fn", "tn")}
    return metrics_from_counts(sums["tp"], sums["fp"], sums["fn"], sums["tn"], pixel_area_ha)


def read_grid(path):
    with rasterio.open(path) as src:
        return src.read(1), src.profile.copy()


def load_pair_references(config, pair, profile, valid):
    """Rasterise each configured reference with its evaluation mask on the analysis grid."""
    ems_dir = config["ems"]["dir"]
    crs = profile["crs"]
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000
    refs = []
    for spec in pair["validation"]["references"]:
        prod = spec["product"]
        obs = ems_layer_path(ems_dir, prod, "observedEventA")
        aoi = ems_layer_path(ems_dir, prod, "areaOfInterestA")
        if obs is None or aoi is None:
            print(f"  WARNING: {prod} layers not found under {ems_dir}; run scripts/fetch_ems.py")
            continue
        gdf = load_reference(obs, crs)
        eval_mask, na_frac = evaluation_mask(aoi, ems_layer_path(ems_dir, prod, "imageFootprintA"),
                                             profile, crs)
        aoi_px = int(eval_mask.sum())
        eval_mask &= valid  # inside the Sentinel-1 footprint
        refs.append({
            "spec": spec,
            "raster": rasterise_geoms(gdf.geometry, profile),
            "trace": rasterise_geoms(load_flood_trace(obs, crs).geometry, profile).astype(bool),
            "eval": eval_mask,
            "meta": {
                "label": spec.get("label", spec["name"]), "image_time": spec.get("image_time"),
                "independent": spec.get("independent", True), "product": prod,
                "reference_polygon_area_ha": round(float(gdf.geometry.area.sum()) / 10000, 1),
                "not_analysed_fraction_of_aoi": round(float(na_frac), 4),
                "scored_area_ha": round(float(eval_mask.sum()) * pixel_ha, 1),
                "sar_coverage_of_scored_aoi": round(float(eval_mask.sum()) / aoi_px, 4) if aoi_px else 0.0,
            },
        })
    return refs


def score(mask, refs, pixel_ha):
    """Per-reference and pooled metrics for one flood mask."""
    per_ref = {r["spec"]["name"]: compute_metrics(mask, r["raster"], r["eval"], pixel_ha) for r in refs}
    return per_ref, pool_metrics(list(per_ref.values()), pixel_ha)


def flood_trace_share(mask, refs, pixel_ha):
    """Share of false positives (inside the scored area) that fall on EMS 'Flood trace' ground."""
    out = {}
    for r in refs:
        fp = (mask == 1) & (r["raster"] == 0) & r["eval"]
        n_fp = int(fp.sum())
        n_tr = int((fp & r["trace"]).sum())
        out[r["spec"]["name"]] = {"false_positive_ha": round(n_fp * pixel_ha, 1),
                                  "on_flood_trace_ha": round(n_tr * pixel_ha, 1),
                                  "share": round(n_tr / n_fp, 3) if n_fp else 0.0}
    return out


def signal_separation(change_vv, refs, excluded):
    """Mean / std of dVV inside vs outside the references (scored, classifiable pixels)."""
    inside = np.zeros_like(excluded)
    scored = np.zeros_like(excluded)
    for r in refs:
        inside |= (r["raster"] == 1) & r["eval"]
        scored |= r["eval"]
    scored &= ~excluded
    a, b = change_vv[scored & inside], change_vv[scored & ~inside]
    return {"mean_dvv_inside_db": round(float(np.nanmean(a)), 2) if a.size else None,
            "std_dvv_inside_db": round(float(np.nanstd(a)), 2) if a.size else None,
            "mean_dvv_outside_db": round(float(np.nanmean(b)), 2) if b.size else None,
            "std_dvv_outside_db": round(float(np.nanstd(b)), 2) if b.size else None}


def run_pair_validation(config, pair):
    """
    Score a pair's Otsu flood mask against its references, sweep thresholds
    for the best-case calibrated result, and write data/validation/<pair>.json
    plus flood_calibrated.tif in the pair's analysis directory.
    """
    out_dir = pair_dir(config, pair)
    pixel_ha = config["processing"]["spacing"] ** 2 / 10000
    min_px = min_mapping_pixels(config)
    with open(os.path.join(out_dir, "change_summary.json"), encoding="utf-8") as f:
        change_summary = json.load(f)
    metric, profile = read_grid(os.path.join(out_dir, "metric.tif"))
    excluded = read_grid(os.path.join(out_dir, "excluded.tif"))[0].astype(bool)
    otsu_mask = read_grid(os.path.join(out_dir, "flood_otsu.tif"))[0]
    change_vv = read_grid(os.path.join(out_dir, "change_VV.tif"))[0]

    refs = load_pair_references(config, pair, profile, np.isfinite(metric))
    if not refs:
        raise RuntimeError(f"No references could be loaded for pair {pair['name']}")
    independent = all(r["meta"]["independent"] for r in refs)

    otsu_per_ref, otsu_pooled = score(otsu_mask, refs, pixel_ha)

    sweep = []
    for t in SWEEP:
        _, pooled = score(classify(metric, t, excluded, min_px), refs, pixel_ha)
        sweep.append({"threshold_db": float(t), **{k: pooled[k] for k in
                      ("iou", "precision", "recall", "detected_area_ha")}})
    t_cal = max(sweep, key=lambda s: s["iou"])["threshold_db"]
    cal_mask = classify(metric, t_cal, excluded, min_px)
    cal_per_ref, cal_pooled = score(cal_mask, refs, pixel_ha)
    write_grid_raster(cal_mask, profile, os.path.join(out_dir, "flood_calibrated.tif"),
                      dtype="uint8", nodata=None)
    vectorise_mask(cal_mask, profile).to_file(os.path.join(out_dir, "flood_calibrated.gpkg"), driver="GPKG")

    summary = {
        "pair": pair["name"], "label": pair.get("label"),
        "pre": pair["pre"], "post": pair["post"], "post_time": pair.get("post_time"),
        "track": pair["track"],
        "references_independent": independent,
        "note": None if independent else
        "Reference derived from the same Sentinel-1 acquisition: consistency check, not independent validation.",
        "references": {r["spec"]["name"]: r["meta"] for r in refs},
        "otsu": {"threshold_db": change_summary["otsu_threshold_db"], "pooled": otsu_pooled,
                 "per_reference": otsu_per_ref,
                 "false_positives_on_flood_trace": flood_trace_share(otsu_mask, refs, pixel_ha)},
        "calibrated_best_case": {"threshold_db": t_cal, "pooled": cal_pooled,
                                 "per_reference": cal_per_ref},
        "threshold_sweep": sweep,
        "signal_separation": signal_separation(change_vv, refs, excluded),
        "flooded_ha_full_bbox": {"otsu": change_summary["flooded_ha"],
                                 "calibrated": round(float(cal_mask.sum()) * pixel_ha, 1)},
    }
    os.makedirs("data/validation", exist_ok=True)
    path = os.path.join("data", "validation", f"validation_{pair['name']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    tag = "" if independent else "  [same-image consistency check]"
    print(f"[{pair['name']}] Otsu {summary['otsu']['threshold_db']} dB: IoU {otsu_pooled['iou']} "
          f"P {otsu_pooled['precision']} R {otsu_pooled['recall']} | calibrated {t_cal} dB: "
          f"IoU {cal_pooled['iou']}{tag}")
    return summary


if __name__ == "__main__":
    import sys
    from src.utils.config import get_pair
    cfg = load_config()
    for n in sys.argv[1:] or [p["name"] for p in cfg["pairs"]]:
        run_pair_validation(cfg, get_pair(cfg, n))
