# src/pipeline/process.py
"""
Geocode Sentinel-1 GRD passes to gamma-naught RTC backscatter (dB) with
pyroSAR / SNAP. A pass given as several consecutive frames is joined with
SNAP SliceAssembly inside the same graph.
"""
import glob
import os

from src.utils.config import get_passes, load_config


def rtc_outputs(rtc_dir, date_str):
    """Existing VV/VH gamma0 RTC GeoTIFFs for an acquisition date."""
    compact = date_str.replace("-", "")
    return sorted(f for f in glob.glob(os.path.join(rtc_dir, f"*{compact}*gamma0-rtc*.tif")))


def bbox_subset(bbox):
    """pyroSAR subset geometry (EPSG:4326 dict) for a [lon_min, lat_min, lon_max, lat_max] bbox."""
    lon_min, lat_min, lon_max, lat_max = bbox
    return {"xmin": lon_min, "ymin": lat_min, "xmax": lon_max, "ymax": lat_max}


def output_problems(paths, pols, sample_step=10):
    """
    Problems with a pass's RTC outputs: a polarisation with no GeoTIFF, or a
    GeoTIFF with no non-zero data (SNAP writes 0 as no-data). Empty list if OK.
    """
    import numpy as np
    import rasterio

    problems = []
    for pol in pols:
        match = [f for f in paths if f"_{pol}_" in os.path.basename(f)]
        if not match:
            problems.append(f"no {pol} output")
            continue
        with rasterio.open(match[0]) as src:
            a = src.read(1, out_shape=(max(1, src.height // sample_step), max(1, src.width // sample_step)))
        if not np.any(np.isfinite(a) & (a != 0)):
            problems.append(f"{pol} output contains no data")
    return problems


def use_subset(config, date_str):
    """Whether to subset a pass to the bbox in SNAP (off for tracks in processing.no_subset_tracks)."""
    if not config["processing"].get("subset_to_bbox"):
        return False
    tracks = {p["date"]: p["track"] for p in get_passes(config)}
    return tracks.get(date_str) not in set(config["processing"].get("no_subset_tracks", []))


def process_pass(frame_paths, date_str, config):
    """
    Process the frames of one pass to gamma0 RTC GeoTIFFs in paths.rtc_output.
    Skips the pass if VV and VH outputs for its date already exist.
    """
    from pyroSAR.snap import geocode

    outdir = config["paths"]["rtc_output"]
    os.makedirs(outdir, exist_ok=True)
    existing = rtc_outputs(outdir, date_str)
    pols = config["processing"]["polarizations"]
    if all(any(f"_{p}_" in os.path.basename(f) for f in existing) for p in pols):
        print(f"  RTC outputs already exist for {date_str}, skipping")
        return existing

    os.environ["SNAP_AUX_PATH"] = config["paths"]["snap_aux"]
    shapefile = (bbox_subset(config["study_area"]["processing_bbox"])
                 if use_subset(config, date_str) else None)
    infile = frame_paths if len(frame_paths) > 1 else frame_paths[0]
    print(f"  Geocoding {date_str} ({len(frame_paths)} frame(s))")

    geocode(
        infile=infile,
        outdir=outdir,
        shapefile=shapefile,
        t_srs=config["processing"]["crs"],
        spacing=config["processing"]["spacing"],
        polarizations=pols,
        scaling="dB",
        removeS1BorderNoise=True,
        removeS1BorderNoiseMethod="pyroSAR",
        removeS1ThermalNoise=True,
        geocoding_type="Range-Doppler",
        terrainFlattening=True,
        demName=config["processing"]["dem"],
        speckleFilter=False,
        refarea="gamma0",
        export_extra=["localIncidenceAngle"],
        cleanup=True,
    )
    # pyroSAR writes a *_error.log instead of raising when SNAP fails
    compact = date_str.replace("-", "")
    logs = glob.glob(os.path.join(outdir, f"*{compact}*_error.log"))
    outputs = rtc_outputs(outdir, date_str)
    problems = ([f"SNAP error log {os.path.basename(f)}" for f in logs]
                + output_problems(outputs, pols))
    if problems:
        raise RuntimeError(f"Geocoding failed for {date_str}: " + "; ".join(problems))
    print(f"  Geocoding complete: {date_str}")
    return outputs


if __name__ == "__main__":
    import sys
    cfg = load_config()
    process_pass(sys.argv[2:], sys.argv[1], cfg)
