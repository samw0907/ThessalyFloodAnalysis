# scripts/fetch_ems.py
# Download the Copernicus EMS Rapid Mapping products referenced in the config
# (pairs[*].validation.references[*].product) and extract their vector layers
# and water-depth rasters to ems.dir/<product>/. The activation record (AOIs,
# products, source-image times) is saved to ems.dir/api/<activation>.json.
# Run from the project root: python scripts/fetch_ems.py
import json
import os
import sys
import zipfile

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.utils.config import load_config  # noqa: E402

KEEP_EXT = (".shp", ".shx", ".dbf", ".prj", ".cpg", ".tif", ".xml", ".xlsx")


def product_urls(activation_record):
    """Map 'EMSR692_AOI02_DEL_MONIT01_v3' style product names to download URLs."""
    urls = {}
    for aoi in activation_record["aois"]:
        for p in aoi["products"]:
            if p.get("downloadPath"):
                name = os.path.basename(p["downloadPath"]).replace(".zip", "")
                urls[name] = p["downloadPath"]
    return urls


def main():
    cfg = load_config()
    ems_dir = cfg["ems"]["dir"]
    os.makedirs(os.path.join(ems_dir, "api"), exist_ok=True)
    os.makedirs(os.path.join(ems_dir, "zips"), exist_ok=True)

    r = requests.get(cfg["ems"]["api"], timeout=120)
    r.raise_for_status()
    record = r.json()["results"][0]
    with open(os.path.join(ems_dir, "api", f"{cfg['ems']['activation']}.json"), "w", encoding="utf-8") as f:
        json.dump(r.json(), f)
    urls = product_urls(record)

    wanted = sorted({ref["product"] for p in cfg["pairs"] for ref in p["validation"]["references"]})
    for name in wanted:
        out_dir = os.path.join(ems_dir, name)
        if os.path.isdir(out_dir) and os.listdir(out_dir):
            print(f"Already extracted: {name}")
            continue
        if name not in urls:
            raise KeyError(f"{name} not found in the {cfg['ems']['activation']} activation record")
        zpath = os.path.join(ems_dir, "zips", f"{name}.zip")
        if not os.path.exists(zpath):
            print(f"Downloading {name}")
            with requests.get(urls[name], stream=True, timeout=300) as resp:
                resp.raise_for_status()
                with open(zpath, "wb") as f:
                    for chunk in resp.iter_content(1 << 20):
                        f.write(chunk)
        with zipfile.ZipFile(zpath) as zf:
            members = [m for m in zf.namelist()
                       if m.lower().endswith(KEEP_EXT) and "/" not in m and ".." not in m]
            zf.extractall(out_dir, members=members)
        print(f"Extracted {len(members)} files: {name}")


if __name__ == "__main__":
    main()
