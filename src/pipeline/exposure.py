# src/pipeline/exposure.py
"""
Building exposure: per-building flood depth and depth band.

Depth bands (m): < 0.6, 0.6-1.5, 1.5-2.4, > 2.4 (about 2 / 5 / 8 ft), plus
"in extent, depth unknown" for buildings inside the flood extent where no
depth could be estimated.
"""
import numpy as np

BAND_EDGES = (0.6, 1.5, 2.4)
BAND_LABELS = ("< 0.6 m", "0.6-1.5 m", "1.5-2.4 m", "> 2.4 m")
UNKNOWN = "in extent, depth unknown"
NOT_FLOODED = "not flooded"


def depth_bands(depths, flooded):
    """
    Depth band label per building: NOT_FLOODED outside the extent, UNKNOWN
    in the extent without a depth, otherwise the band (a depth exactly on an
    edge goes to the deeper band; 0 m goes to the shallowest band).
    """
    d = np.asarray(depths, dtype=float)
    f = np.asarray(flooded, dtype=bool)
    idx = np.searchsorted(BAND_EDGES, np.nan_to_num(d, nan=0.0), side="right")
    labels = np.array(BAND_LABELS, dtype=object)[idx]
    labels[f & ~np.isfinite(d)] = UNKNOWN
    labels[~f] = NOT_FLOODED
    return labels.tolist()


def depth_band(depth, flooded=True):
    """Depth band label for one building (see depth_bands)."""
    return depth_bands([np.nan if depth is None else depth], [flooded])[0]


# --- per-building sampling of the depth grid ---------------------------------

def centroid_cells(geoms, transform, shape):
    """
    Grid cell (row, col) at each building's centre point; -1 where the centre
    lies outside the grid. Most footprints are smaller than one 20 m cell, so
    one sample per building is appropriate (and matches QGIS 'Sample raster
    values' on building centroids).
    """
    import shapely

    xy = shapely.get_coordinates(shapely.centroid(np.asarray(geoms, dtype=object)))
    cols, rows = ~transform * (xy[:, 0], xy[:, 1])
    rows, cols = np.floor(rows).astype(np.int64), np.floor(cols).astype(np.int64)
    outside = (rows < 0) | (rows >= shape[0]) | (cols < 0) | (cols >= shape[1])
    rows[outside], cols[outside] = -1, -1
    return rows, cols


def sample_cells(raster, rows, cols, fill=np.nan):
    """Raster values at (rows, cols); fill where the index is -1."""
    out = np.full(rows.shape, fill, dtype=np.result_type(raster.dtype, type(fill)))
    ok = rows >= 0
    out[ok] = raster[rows[ok], cols[ok]]
    return out


def band_table(bands, labels=BAND_LABELS + (UNKNOWN,)):
    """Count of buildings per band label (flooded buildings only), in band order."""
    from collections import Counter
    c = Counter(bands)
    return {label: int(c.get(label, 0)) for label in labels}


def load_buildings(config, crs):
    """
    Building footprints inside the processing bbox, in the analysis CRS.
    Reads the Microsoft GlobalML GeoJSON-lines tiles once and caches the
    clipped set at buildings.cache.
    """
    import glob
    import gzip
    import json
    import os

    import geopandas as gpd
    from shapely.geometry import box, shape

    cache = config["buildings"]["cache"]
    if os.path.exists(cache):
        return gpd.read_file(cache).to_crs(crs)
    bbox = box(*config["study_area"]["processing_bbox"])
    geoms, conf = [], []
    for path in sorted(glob.glob(os.path.join(config["buildings"]["dir"], "*.csv.gz"))):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                feat = json.loads(line)
                g = shape(feat["geometry"])
                if bbox.contains(g.centroid):
                    geoms.append(g)
                    conf.append(feat.get("properties", {}).get("confidence"))
    gdf = gpd.GeoDataFrame({"confidence": conf}, geometry=geoms, crs=4326)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    gdf.to_file(cache, driver="GPKG")
    print(f"  cached {len(gdf):,} building footprints in the bbox to {cache}")
    return gdf.to_crs(crs)


def classify_buildings(rows, cols, depth, origin):
    """
    Per building, sampled at its centre cell: depth (m; NaN if dry) from the
    depth raster, and source from the extent origin raster (1 = SAR-observed
    flood -> 'observed', 2 = water inferred by FLEXTH expansion -> 'inferred',
    otherwise None). Returns (depth, source list, band list).
    """
    d = sample_cells(depth.astype(np.float32), rows, cols)
    o = sample_cells(origin, rows, cols, fill=0)
    flooded = np.isfinite(d) & (o > 0)
    d = np.where(flooded, d, np.nan)
    source = np.where(o == 1, "observed", np.where(o == 2, "inferred", None))
    return d, source.tolist(), depth_bands(d, flooded)


def exposure_summary(source, bands):
    """Building counts per depth band, split by source (observed / inferred) and in total."""
    out = {}
    for src_name in ("observed", "inferred"):
        out[src_name] = band_table([b for s, b in zip(source, bands) if s == src_name])
    out["total"] = {k: out["observed"][k] + out["inferred"][k] for k in out["observed"]}
    return out
