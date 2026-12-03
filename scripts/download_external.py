# scripts/download_external.py
# Download the external datasets that are not fetched by the other scripts,
# each into its own folder under data/external/:
#   fabdem        FABDEM v1-2 10-degree zip (~840 MB, resumable); extracts the
#                 1-degree tiles covering the study area      -> dem/fabdem/
#   buildings     Microsoft Global ML Building Footprints tiles over the
#                 study area (~90 MB)                          -> buildings/microsoft/
#   flexth        FLEXTH script and licence (EC JRC, EUPL 1.2) -> flexth/
#   naturalearth  Natural Earth 1:110m countries (locator map) -> naturalearth/
# Existing files are kept. Downloads are data only and are never executed here.
# Run from the project root: python scripts/download_external.py [fabdem buildings flexth naturalearth]
import csv
import math
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402

from src.utils.config import load_config  # noqa: E402

FABDEM_ZIP = "https://data.bris.ac.uk/datasets/s5hqmjcdj8yo2ibzi9b4ew3sn/N30E020-N40E030_FABDEM_V1-2.zip"
MS_INDEX = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
FLEXTH_RAW = "https://code.europa.eu/api/v4/projects/floods%2Ffloods-river%2Fflexth/repository/files/{}/raw?ref=main"
FLEXTH_FILES = ["FLEXTH.py", "Licence.txt", "Notice.txt", "README.md", "Parameters.md", "VERSION"]
NATURAL_EARTH = "https://naciscdn.org/naturalearth/110m/cultural/ne_110m_admin_0_countries.zip"


def fetch(url, path, resume=False, timeout=300):
    """Download url to path via a .part file; resume with an HTTP Range request if allowed."""
    if os.path.exists(path):
        print(f"  exists: {path}")
        return path
    part = path + ".part"
    start = os.path.getsize(part) if resume and os.path.exists(part) else 0
    headers = {"Range": f"bytes={start}-"} if start else {}
    with requests.get(url, stream=True, timeout=timeout, headers=headers) as r:
        r.raise_for_status()
        mode = "ab" if start and r.status_code == 206 else "wb"
        with open(part, mode) as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    os.replace(part, path)
    print(f"  downloaded: {path}")
    return path


def one_degree_tiles(bbox):
    """FABDEM-style tile names (e.g. N39E021) covering a lon/lat bbox (northern/eastern hemisphere)."""
    lon0, lat0, lon1, lat1 = bbox
    return [f"N{lat:02d}E{lon:03d}" for lat in range(math.floor(lat0), math.floor(lat1) + 1)
            for lon in range(math.floor(lon0), math.floor(lon1) + 1)]


def quadkey(lat, lon, zoom=9):
    """Bing Maps quadkey of the tile containing (lat, lon), as used by the Microsoft footprints index."""
    s = math.sin(math.radians(lat))
    x = (lon + 180) / 360
    y = 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)
    n = 2 ** zoom
    tx, ty = int(x * n), int(y * n)
    return "".join(str(((tx >> i) & 1) + (((ty >> i) & 1) << 1)) for i in range(zoom - 1, -1, -1))


def bbox_quadkeys(bbox, step=0.05, zoom=9):
    lon0, lat0, lon1, lat1 = bbox
    lats = [lat0 + i * step for i in range(int((lat1 - lat0) / step) + 2)]
    lons = [lon0 + j * step for j in range(int((lon1 - lon0) / step) + 2)]
    return {quadkey(min(la, lat1), min(lo, lon1), zoom) for la in lats for lo in lons}


def safe_member(name):
    """True for a plain file name inside a zip (no folders or parent references)."""
    return "/" not in name and "\\" not in name and ".." not in name


def fabdem(config, base):
    out = os.path.join(base, "dem", "fabdem")
    os.makedirs(out, exist_ok=True)
    zpath = fetch(FABDEM_ZIP, os.path.join(out, os.path.basename(FABDEM_ZIP)), resume=True, timeout=600)
    wanted = {f"{t}_FABDEM_V1-2.tif" for t in one_degree_tiles(config["study_area"]["processing_bbox"])}
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():
            if name in wanted and safe_member(name) and not os.path.exists(os.path.join(out, name)):
                z.extract(name, out)
                print(f"  extracted: {name}")


def buildings(config, base):
    out = os.path.join(base, "buildings", "microsoft")
    os.makedirs(out, exist_ok=True)
    index = fetch(MS_INDEX, os.path.join(out, "dataset-links.csv"))
    keys = bbox_quadkeys(config["study_area"]["processing_bbox"])
    with open(index, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["Location"] == "Greece" and r["QuadKey"] in keys]
    print(f"  {len(rows)} Greece tiles over the study area")
    for r in rows:
        fetch(r["Url"], os.path.join(out, f"{r['QuadKey']}_{os.path.basename(r['Url'])}"))


def flexth(config, base):
    out = os.path.join(base, "flexth")
    os.makedirs(out, exist_ok=True)
    for name in FLEXTH_FILES:
        fetch(FLEXTH_RAW.format(name), os.path.join(out, name), timeout=120)


def naturalearth(config, base):
    out = os.path.join(base, "naturalearth")
    os.makedirs(out, exist_ok=True)
    fetch(NATURAL_EARTH, os.path.join(out, os.path.basename(NATURAL_EARTH)), timeout=120)


TASKS = {"fabdem": fabdem, "buildings": buildings, "flexth": flexth, "naturalearth": naturalearth}

if __name__ == "__main__":
    cfg = load_config()
    for task in sys.argv[1:] or TASKS:
        print(task)
        TASKS[task](cfg, cfg["paths"]["external"])
