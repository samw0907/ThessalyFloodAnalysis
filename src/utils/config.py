# src/utils/config.py
import glob
import os

import yaml
from dotenv import load_dotenv

# Load environment variables (CDSE / AWS credentials) from config/.env if present
load_dotenv(dotenv_path="config/.env")

# Config entries that hold local filesystem paths and may use "~"
_EXPAND_PATHS = [("terrain", "srtm_dir"), ("paths", "snap_aux")]


def load_config(path="config/pipeline_config.yaml"):
    """Load the pipeline config as a dictionary, expanding '~' in local tool paths."""
    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    for section, key in _EXPAND_PATHS:
        value = config.get(section, {}).get(key)
        if isinstance(value, str):
            config[section][key] = os.path.expanduser(value)
    return config


def get_passes(config):
    """
    Unique Sentinel-1 passes needed by the configured pairs, in processing
    order (each pair's pre-event pass, then its post-event pass).
    Returns a list of dicts {date, track, direction}.
    """
    passes, seen = [], set()
    for pair in config["pairs"]:
        for date_str in (pair["pre"], pair["post"]):
            key = (date_str, pair["track"])
            if key not in seen:
                seen.add(key)
                passes.append({"date": date_str, "track": pair["track"],
                               "direction": pair.get("direction")})
    return passes


def get_pair(config, name):
    """Return the pair dict with the given name."""
    for pair in config["pairs"]:
        if pair["name"] == name:
            return pair
    raise KeyError(f"No pair named {name!r} in config")


def ems_layer_path(ems_dir, product, layer):
    """
    Path to one layer of an extracted Copernicus EMS product, e.g.
    ems_layer_path("data/external/ems", "EMSR692_AOI02_DEL_MONIT01_v3",
    "observedEventA") -> ".../EMSR692_AOI02_DEL_MONIT01_observedEventA_v3.shp".
    Returns None if the layer is not present.
    """
    stem, version = product.rsplit("_", 1)
    path = os.path.join(ems_dir, product, f"{stem}_{layer}_{version}.shp")
    if os.path.exists(path):
        return path
    hits = glob.glob(os.path.join(ems_dir, product, f"*_{layer}_v*.shp"))
    return hits[0] if hits else None


def get_cdse_credentials():
    """Return CDSE credentials from environment."""
    user = os.getenv("CDSE_USER")
    password = os.getenv("CDSE_PASSWORD")
    if not user or not password:
        raise EnvironmentError("CDSE_USER or CDSE_PASSWORD not set in environment")
    return user, password


def get_aws_credentials():
    """Return AWS credentials from environment."""
    key = os.getenv("AWS_ACCESS_KEY_ID")
    secret = os.getenv("AWS_SECRET_ACCESS_KEY")
    region = os.getenv("AWS_DEFAULT_REGION")
    if not key or not secret:
        raise EnvironmentError("AWS credentials not set in environment")
    return key, secret, region
