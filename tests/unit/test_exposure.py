import numpy as np

from src.pipeline.exposure import BAND_LABELS, NOT_FLOODED, UNKNOWN, depth_band, depth_bands


def test_band_edges():
    assert depth_band(0.0) == BAND_LABELS[0]
    assert depth_band(0.59) == BAND_LABELS[0]
    assert depth_band(0.6) == BAND_LABELS[1]        # edges belong to the deeper band
    assert depth_band(1.49) == BAND_LABELS[1]
    assert depth_band(1.5) == BAND_LABELS[2]
    assert depth_band(2.4) == BAND_LABELS[3]
    assert depth_band(6.0) == BAND_LABELS[3]


def test_unknown_and_not_flooded():
    assert depth_band(np.nan) == UNKNOWN
    assert depth_band(None) == UNKNOWN
    assert depth_band(1.0, flooded=False) == NOT_FLOODED


def test_vectorised():
    out = depth_bands([0.3, np.nan, 2.0, 3.0], [True, True, True, False])
    assert out == [BAND_LABELS[0], UNKNOWN, BAND_LABELS[2], NOT_FLOODED]


def test_centroid_cells_one_cell_per_building():
    from rasterio.transform import from_origin
    from shapely.geometry import box

    from src.pipeline.exposure import centroid_cells, sample_cells

    t = from_origin(0, 100, 20, 20)                 # 5 x 5 grid of 20 m cells
    geoms = [box(2, 82, 8, 88),                     # centre (5, 85) -> cell (0, 0)
             box(12, 82, 18, 88),                   # centre (15, 85) -> same cell, still its own row
             box(30, 50, 50, 70),                   # centre (40, 60) -> cell (2, 2)
             box(500, 500, 510, 510)]               # off the grid
    rows, cols = centroid_cells(geoms, t, (5, 5))
    assert rows.tolist() == [0, 0, 2, -1] and cols.tolist() == [0, 0, 2, -1]
    r = np.arange(25, dtype=np.float32).reshape(5, 5)
    v = sample_cells(r, rows, cols)
    assert v[:3].tolist() == [0.0, 0.0, 12.0] and np.isnan(v[3])


def test_band_table():
    from src.pipeline.exposure import band_table
    t = band_table([BAND_LABELS[0], BAND_LABELS[0], UNKNOWN])
    assert t[BAND_LABELS[0]] == 2 and t[UNKNOWN] == 1 and t[BAND_LABELS[3]] == 0


def test_classify_buildings_observed_vs_inferred():
    from src.pipeline.exposure import classify_buildings, exposure_summary
    rows = np.array([0, 0, 0, -1])
    cols = np.array([0, 1, 3, -1])
    depth = np.array([[0.3, 1.6, 2.0, np.nan]], dtype=np.float32)
    origin = np.array([[1, 2, 1, 0]], dtype=np.uint8)
    d, source, bands = classify_buildings(rows, cols, depth, origin)
    assert source == ["observed", "inferred", None, None]
    assert d[1] == np.float32(1.6) and bands[1] == BAND_LABELS[2]
    assert np.isnan(d[2]) and bands[2] == NOT_FLOODED     # dry cell
    s = exposure_summary(source, bands)
    assert s["observed"][BAND_LABELS[0]] == 1 and s["inferred"][BAND_LABELS[2]] == 1
    assert s["total"][BAND_LABELS[2]] == 1
