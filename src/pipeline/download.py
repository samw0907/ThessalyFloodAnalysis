# src/pipeline/download.py
"""
Search and download Sentinel-1 IW GRD passes from the Copernicus Data Space
Ecosystem (CDSE).

A satellite pass is distributed as consecutive ~25 s frames. Where the study
area straddles a frame boundary, a single frame covers only part of it, so a
pass is selected by date and relative orbit (track) and every frame of that
pass intersecting the bbox is kept. The frames are later joined with SNAP
SliceAssembly. Catalogue searches need no credentials; downloads do.
"""
import json
import os
import time

import requests
from shapely import wkt
from shapely.geometry import box
from shapely.ops import unary_union
from datetime import datetime, timedelta

from src.utils.config import load_config, get_cdse_credentials, get_passes

CATALOGUE_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
DOWNLOAD_URL = "https://download.dataspace.copernicus.eu/odata/v1/Products({id})/$value"
TOKEN_URL = ("https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
             "protocol/openid-connect/token")


def get_access_token(user, password):
    """Authenticate with CDSE and return an access token (valid ~10 min)."""
    response = requests.post(
        TOKEN_URL,
        data={"client_id": "cdse-public", "username": user,
              "password": password, "grant_type": "password"},
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["access_token"]


def pass_filter(bbox, date_str, track, product_type):
    """OData $filter for one day's products on a relative orbit intersecting bbox."""
    lon_min, lat_min, lon_max, lat_max = bbox
    day_end = (datetime.strptime(date_str, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    return (
        "Collection/Name eq 'SENTINEL-1' "
        "and Attributes/OData.CSC.StringAttribute/any(att:att/Name eq 'productType' "
        f"and att/OData.CSC.StringAttribute/Value eq '{product_type}') "
        "and Attributes/OData.CSC.IntegerAttribute/any(att:att/Name eq 'relativeOrbitNumber' "
        f"and att/OData.CSC.IntegerAttribute/Value eq {int(track)}) "
        f"and ContentDate/Start gt {date_str}T00:00:00.000Z "
        f"and ContentDate/Start lt {day_end}T00:00:00.000Z "
        "and OData.CSC.Intersects(area=geography'SRID=4326;POLYGON(("
        f"{lon_min} {lat_min},{lon_max} {lat_min},{lon_max} {lat_max},"
        f"{lon_min} {lat_max},{lon_min} {lat_min}))')"
    )


def product_footprint(product):
    """Shapely footprint (EPSG:4326) of a CDSE product record."""
    return wkt.loads(product["Footprint"].split(";", 1)[1].rstrip("'"))


def bbox_coverage(geom, bbox):
    """Fraction of the lon/lat bbox covered by a geometry."""
    aoi = box(*bbox)
    return geom.intersection(aoi).area / aoi.area


def select_frames(products, bbox, min_coverage=0.01):
    """
    From the frames of one pass, keep those covering at least `min_coverage`
    of the bbox, sorted by acquisition start (the order SliceAssembly needs).
    Returns (frames, combined_coverage).
    """
    frames = [p for p in products if bbox_coverage(product_footprint(p), bbox) >= min_coverage]
    frames.sort(key=lambda p: p["ContentDate"]["Start"])
    datatakes = {p["Name"].split("_")[7] for p in frames}
    if len(datatakes) > 1:
        raise RuntimeError(f"Frames from more than one datatake: {sorted(datatakes)}")
    combined = (bbox_coverage(unary_union([product_footprint(p) for p in frames]), bbox)
                if frames else 0.0)
    return frames, combined


def search_pass(bbox, date_str, track, config):
    """
    Return (frames, combined_coverage) for the pass on `date_str` along
    relative orbit `track`. frames is empty if no product was found.
    """
    scfg = config["scenes"]
    flt = pass_filter(bbox, date_str, track, scfg["product_type"])
    response = requests.get(CATALOGUE_URL, params={"$filter": flt, "$top": 20}, timeout=60)
    response.raise_for_status()
    products = response.json().get("value", [])
    return select_frames(products, bbox, scfg.get("min_frame_coverage", 0.01))


def _fetch_to_part(url, part, token):
    """
    Stream url into the .part file from the start. The CDSE download service
    does not support HTTP Range requests (it answers 416), so an interrupted
    transfer cannot be resumed and is restarted from zero.
    """
    with requests.get(url, headers={"Authorization": f"Bearer {token}"},
                      stream=True, timeout=120) as response:
        response.raise_for_status()
        with open(part, "wb") as f:
            for chunk in response.iter_content(chunk_size=1 << 20):
                f.write(chunk)


def download_product(product, output_dir, user, password, max_attempts=8):
    """
    Download one product zip to output_dir. Skips files already complete;
    writes to a .part file and renames only once the size matches, so an
    interrupted download is never mistaken for a finished one. Failed or
    truncated transfers are retried (from zero) up to max_attempts times.
    """
    name = product["Name"].replace(".SAFE", "")
    output_path = os.path.join(output_dir, f"{name}.zip")
    expected = product.get("ContentLength")
    if os.path.exists(output_path) and (not expected or os.path.getsize(output_path) == expected):
        print(f"  Already downloaded: {name}")
        return output_path

    os.makedirs(output_dir, exist_ok=True)
    part = output_path + ".part"
    url = DOWNLOAD_URL.format(id=product["Id"])
    print(f"  Downloading {name} ({(expected or 0) / 2**30:.2f} GB)", flush=True)
    for attempt in range(1, max_attempts + 1):
        try:
            # fresh token per attempt: CDSE tokens expire after ~10 min
            _fetch_to_part(url, part, get_access_token(user, password))
            if not expected or os.path.getsize(part) == expected:
                break
            print(f"    Transfer ended early at {os.path.getsize(part) / 2**30:.2f} GB; retrying")
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            if attempt == max_attempts:
                raise
            got = os.path.getsize(part) / 2**30 if os.path.exists(part) else 0
            print(f"    Attempt {attempt} failed at {got:.2f} GB ({type(exc).__name__}); "
                  f"retrying in {10 * attempt} s", flush=True)
            time.sleep(10 * attempt)
    size = os.path.getsize(part)
    if expected and size != expected:
        raise IOError(f"Incomplete download of {name}: {size} of {expected} bytes")
    os.replace(part, output_path)
    print(f"  Downloaded: {name}")
    return output_path


def download_pass(pass_info, config, user, password):
    """Search for and download all frames of one pass. Returns an inventory record."""
    bbox = config["study_area"]["processing_bbox"]
    date_str, track = pass_info["date"], pass_info["track"]
    frames, cov = search_pass(bbox, date_str, track, config)
    if not frames:
        raise RuntimeError(f"No Sentinel-1 frames found for {date_str} track {track}")
    print(f"\n{date_str} track {track}: {len(frames)} frame(s), {cov:.1%} of bbox covered")
    paths = [download_product(p, config["paths"]["raw_scenes"], user, password) for p in frames]
    return {"date": date_str, "track": track, "direction": pass_info.get("direction"),
            "frames": [p["Name"] for p in frames], "paths": paths,
            "bbox_coverage": round(cov, 4)}


def write_inventory(inventory, config):
    """Write the download inventory (frame names and local paths) as JSON."""
    path = os.path.join(config["paths"]["raw_scenes"], "inventory.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(inventory, f, indent=2)
    return path


def run_download(config=None):
    """Download every pass needed by the configured pairs. Returns the inventory list."""
    config = config or load_config()
    user, password = get_cdse_credentials()
    inventory = [download_pass(p, config, user, password) for p in get_passes(config)]
    write_inventory(inventory, config)
    return inventory


if __name__ == "__main__":
    for record in run_download():
        print(record["date"], record["track"], record["frames"])
