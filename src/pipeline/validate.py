# src/pipeline/validate.py
"""
Scoring of flood maps against Copernicus EMS delineations.

Each reference product is scored only where it is meaningful: inside its own
area of interest (areaOfInterestA), outside its "Not Analysed" image-footprint
polygons (cloud / no data), and inside the Sentinel-1 footprint. EMS "Flood
trace" features (ground the water has left) are not counted as flood.
"""
import geopandas as gpd
import numpy as np
from rasterio.features import rasterize

from src.utils.config import ems_layer_path

# EMS "notation" values that are not standing flood water
NON_WATER_NOTATIONS = {"Flood trace"}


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
