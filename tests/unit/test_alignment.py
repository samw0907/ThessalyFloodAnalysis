import os
import tempfile

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from src.pipeline.change import compute_log_ratio
from src.pipeline.grid import analysis_grid, snapped_grid, warp_to_grid

CRS = "EPSG:32634"


def _ground_truth(x, y):
    """A smooth synthetic backscatter field (dB) defined in map coordinates."""
    return -12.0 + 3.0 * np.sin(x / 250.0) + 2.0 * np.cos(y / 180.0)


def _write_scene(path, x0, y0, width=60, height=50, res=20.0):
    xs = x0 + res * (np.arange(width) + 0.5)
    ys = y0 - res * (np.arange(height) + 0.5)
    data = _ground_truth(xs[None, :], ys[:, None]).astype(np.float32)
    profile = dict(driver="GTiff", width=width, height=height, count=1, dtype="float32",
                   crs=CRS, transform=from_origin(x0, y0, res, res), nodata=np.nan)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)


def _grid(x0, y0, width, height, res=20.0):
    return {"crs": CRS, "transform": from_origin(x0, y0, res, res), "width": width, "height": height}


def test_offset_scenes_give_zero_change_on_common_grid():
    """Same ground, scenes starting 87 m / 33 m apart (not on the grid lattice): change ~0."""
    with tempfile.TemporaryDirectory() as d:
        pre, post = os.path.join(d, "pre.tif"), os.path.join(d, "post.tif")
        _write_scene(pre, 600013.0, 5000007.0)
        _write_scene(post, 599926.0, 5000040.0, width=70, height=56)
        grid = _grid(600100.0, 4999900.0, 40, 30)
        change = compute_log_ratio(warp_to_grid(pre, grid), warp_to_grid(post, grid))
        assert change.shape == (30, 40)
        assert np.nanmax(np.abs(change)) < 0.05


def test_index_based_differencing_would_be_wrong():
    """Differencing by array index on offset grids produces spurious change."""
    with tempfile.TemporaryDirectory() as d:
        _write_scene(os.path.join(d, "a.tif"), 600000.0, 5000000.0)
        _write_scene(os.path.join(d, "b.tif"), 599900.0, 5000040.0)
        with rasterio.open(os.path.join(d, "a.tif")) as a, rasterio.open(os.path.join(d, "b.tif")) as b:
            naive = b.read(1) - a.read(1)
        assert np.nanmax(np.abs(naive)) > 0.5


def test_pixels_outside_source_are_nan():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "s.tif")
        _write_scene(path, 600000.0, 5000000.0, width=10, height=10)
        out = warp_to_grid(path, _grid(600100.0, 5000000.0, 10, 10))
        assert np.isnan(out[:, -1]).all() and np.isfinite(out[:, 0]).all()


def test_snapped_grid_edges_on_spacing_multiples():
    transform, width, height = snapped_grid((600013.0, 4999007.0, 600987.0, 5000001.0), 20)
    assert transform.c % 20 == 0 and transform.f % 20 == 0
    assert transform.c <= 600013.0 and transform.c + width * 20 >= 600987.0
    assert transform.f >= 5000001.0 and transform.f - height * 20 <= 4999007.0


def test_analysis_grid_covers_bbox_in_utm():
    cfg = {"processing": {"crs": 32634, "spacing": 20},
           "study_area": {"processing_bbox": [21.74, 39.16, 22.93, 39.95]}}
    g = analysis_grid(cfg)
    assert g["transform"].a == 20 and g["transform"].e == -20
    assert g["width"] == pytest.approx(102_600 / 20, rel=0.05)  # ~102.6 km wide at 39.5 N
    assert g["height"] == pytest.approx(88_000 / 20, rel=0.05)  # ~0.79 deg of latitude
