# scripts/download_jrc.py
# Download the JRC Global Surface Water occurrence tile (v1.4, 2021) covering
# the processing bbox, to the path given by paths.jrc_water in the config.
#
# JRC tiles are 10 x 10 degrees and named after their top-left (north-west)
# corner, e.g. 10E_50N covers 10-20E, 40-50N.
# Run from the case-study root: python scripts/download_jrc.py

import os
import sys
import math
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.utils.config import load_config

BASE_URL = "https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/"


def tile_name(lon, lat):
    """JRC GSW tile containing (lon, lat), named by its north-west corner."""
    west = int(math.floor(lon / 10.0) * 10)
    north = int(math.floor(lat / 10.0) * 10 + 10)
    ew = f"{abs(west)}{'E' if west >= 0 else 'W'}"
    ns = f"{abs(north)}{'N' if north >= 0 else 'S'}"
    return f"{ew}_{ns}"


def download_jrc(config=None):
    config = config or load_config()
    out_path = config["paths"]["jrc_water"]
    if os.path.exists(out_path):
        print(f"Already exists: {out_path}")
        return out_path

    lon_min, lat_min, lon_max, lat_max = config["study_area"]["processing_bbox"]
    tiles = {tile_name(lon, lat) for lon in (lon_min, lon_max) for lat in (lat_min, lat_max)}
    if len(tiles) > 1:
        raise RuntimeError(f"Processing bbox spans several JRC tiles {sorted(tiles)}; "
                           "download and mosaic them manually.")
    url = f"{BASE_URL}occurrence_{tiles.pop()}v1_4_2021.tif"

    print(f"Downloading JRC Global Surface Water occurrence: {url}")
    response = requests.get(url, stream=True)
    response.raise_for_status()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        for chunk in response.iter_content(chunk_size=1 << 20):
            f.write(chunk)
    print(f"Downloaded: {out_path}")
    return out_path


if __name__ == "__main__":
    download_jrc()
