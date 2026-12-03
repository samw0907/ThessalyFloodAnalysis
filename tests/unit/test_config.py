import os
import tempfile

import pytest

from src.utils.config import ems_layer_path, get_pair, get_passes, load_config

CONFIG = {
    "pairs": [
        {"name": "a", "track": 102, "direction": "ASCENDING", "pre": "2023-08-26", "post": "2023-09-07"},
        {"name": "b", "track": 175, "direction": "ASCENDING", "pre": "2023-08-31", "post": "2023-09-12"},
        {"name": "c", "track": 102, "direction": "ASCENDING", "pre": "2023-08-26", "post": "2023-09-19"},
    ]
}


def test_passes_are_unique_and_in_pair_order():
    passes = [(p["date"], p["track"]) for p in get_passes(CONFIG)]
    assert passes == [("2023-08-26", 102), ("2023-09-07", 102), ("2023-08-31", 175),
                      ("2023-09-12", 175), ("2023-09-19", 102)]


def test_shared_pre_event_pass_downloaded_once():
    dates = [p["date"] for p in get_passes(CONFIG)]
    assert dates.count("2023-08-26") == 1


def test_get_pair():
    assert get_pair(CONFIG, "b")["post"] == "2023-09-12"
    with pytest.raises(KeyError):
        get_pair(CONFIG, "missing")


def test_ems_layer_path_resolves_versioned_names():
    with tempfile.TemporaryDirectory() as d:
        prod = "EMSR692_AOI02_DEL_MONIT01_v3"
        os.makedirs(os.path.join(d, prod))
        target = os.path.join(d, prod, "EMSR692_AOI02_DEL_MONIT01_observedEventA_v3.shp")
        open(target, "w").close()
        assert ems_layer_path(d, prod, "observedEventA") == target
        assert ems_layer_path(d, prod, "imageFootprintA") is None


def test_project_config_pairs_are_consistent():
    """Every pair's pre-event pass precedes its post-event pass on the same track."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cfg = load_config(os.path.join(root, "config", "pipeline_config.yaml"))
    names = [p["name"] for p in cfg["pairs"]]
    assert len(names) == len(set(names))
    for p in cfg["pairs"]:
        assert p["pre"] < p["post"]
        assert p["post_time"].startswith(p["post"])
        for ref in p["validation"]["references"]:
            assert ref["product"].startswith(cfg["ems"]["activation"])
            assert isinstance(ref["independent"], bool)


def test_use_subset_skips_listed_tracks():
    from src.pipeline.process import use_subset
    cfg = {"processing": {"subset_to_bbox": True, "no_subset_tracks": [175]},
           "pairs": [{"pre": "2023-08-31", "post": "2023-09-12", "track": 175, "direction": "ascending"},
                     {"pre": "2023-08-26", "post": "2023-09-07", "track": 102, "direction": "ascending"}]}
    assert not use_subset(cfg, "2023-09-12")
    assert use_subset(cfg, "2023-09-07")
    cfg["processing"]["subset_to_bbox"] = False
    assert not use_subset(cfg, "2023-09-07")


def test_output_problems_detects_missing_and_empty(tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from src.pipeline.process import output_problems

    def write(name, value):
        path = tmp_path / name
        with rasterio.open(path, "w", driver="GTiff", width=20, height=20, count=1, dtype="float32",
                           crs="EPSG:32634", transform=from_origin(0, 0, 20, 20), nodata=0) as dst:
            dst.write(np.full((20, 20), value, dtype=np.float32), 1)
        return str(path)

    good = write("S1A_x_VV_gamma0-rtc_db.tif", -9.5)
    empty = write("S1A_x_VH_gamma0-rtc_db.tif", 0.0)
    assert output_problems([good], ["VV"]) == []
    assert output_problems([good, empty], ["VV", "VH"]) == ["VH output contains no data"]
    assert output_problems([good], ["VV", "VH"]) == ["no VH output"]
