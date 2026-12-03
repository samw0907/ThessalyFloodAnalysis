import numpy as np
import pytest

from src.pipeline.depth import allocate_nearest, boundary_cells, estimate_depth, focal_mean


def _basin(n=41, slope=0.1, wse=2.0):
    """A V-shaped valley: ground rises 'slope' m per cell either side of the centre column."""
    x = np.abs(np.arange(n) - n // 2) * slope
    dem = np.tile(x, (n, 1)).astype(np.float32)
    flood = dem < wse
    return dem, flood, wse


def test_flat_water_in_valley_recovers_depth():
    """Water level 2 m in a V valley: depth should be 2 m minus ground elevation."""
    dem, flood, wse = _basin()
    depth, est_wse, boundary = estimate_depth(dem, flood, smooth_px=1)
    expected = wse - dem
    # boundary cells sit at ground just below the water line (1.9 m for 0.1 m steps)
    assert np.nanmax(np.abs(est_wse[flood] - 1.9)) < 1e-5
    assert np.nanmax(np.abs(depth[flood] - (expected[flood] - 0.1))) < 1e-5
    assert np.isnan(depth[~flood]).all()


def test_depth_never_negative():
    dem, flood, _ = _basin()
    dem = dem.copy()
    dem[20, 20] = 5.0                       # a mound inside the flood (e.g. DEM spike)
    depth, _, _ = estimate_depth(dem, flood, smooth_px=3)
    assert np.nanmin(depth) >= 0.0
    assert depth[20, 20] == 0.0


def test_edges_against_no_data_or_grid_border_are_not_shorelines():
    """Only edges against dry, valid ground count as shoreline."""
    flood = np.zeros((10, 10), dtype=bool)
    flood[:, :6] = True                     # water from the left grid border to column 5
    invalid = np.zeros((10, 10), dtype=bool)
    invalid[:, 0] = True                    # swath edge
    flood[:, 0] = False
    edge = boundary_cells(flood, invalid)
    assert edge[:, 5].all()                 # shoreline against dry ground
    assert not edge[:, 1].any()             # next to no-data: excluded
    assert not edge[0, 2:5].any() and not edge[9, 2:5].any()  # grid border: excluded


def test_permanent_water_is_part_of_water_body():
    """A river channel inside the flood must not create a false shoreline."""
    dem = np.zeros((15, 15), dtype=np.float32)
    flood = np.ones((15, 15), dtype=bool)
    river = np.zeros((15, 15), dtype=bool)
    river[:, 7] = True
    flood[river] = False
    _, _, boundary = estimate_depth(dem, flood, permanent_water=river, smooth_px=1)
    assert not boundary[:, 6].any() and not boundary[:, 8].any()


def test_allocate_nearest_and_focal_mean():
    vals = np.array([[1.0, 0, 0, 3.0]], dtype=np.float32)
    src = np.array([[True, False, False, True]])
    assert allocate_nearest(vals, src).tolist() == [[1.0, 1.0, 3.0, 3.0]]
    sm = focal_mean(np.array([[1.0, 2.0, 3.0]]), np.array([[True, True, False]]), 3)
    assert sm[0, 0] == pytest.approx(1.5) and np.isnan(sm[0, 2])


def test_no_boundary_gives_nan():
    dem = np.zeros((5, 5), dtype=np.float32)
    flood = np.ones((5, 5), dtype=bool)
    invalid = np.zeros((5, 5), dtype=bool)
    invalid[0, :] = invalid[-1, :] = invalid[:, 0] = invalid[:, -1] = True
    flood[invalid] = False
    depth, _, _ = estimate_depth(dem, flood, invalid=invalid)
    assert np.isnan(depth[flood]).all()


def test_depth_stats():
    from src.pipeline.depth import depth_stats
    d = np.array([[0.0, 1.0, 2.0, np.nan]], dtype=np.float32)
    s = depth_stats(d, pixel_ha=1.0)
    assert s["estimated_ha"] == 3.0
    assert s["median_m"] == 1.0 and s["zero_depth_share"] == pytest.approx(1 / 3, abs=1e-3)
    assert depth_stats(np.full((2, 2), np.nan), 0.04) == {"estimated_ha": 0.0}


def test_load_dem_mosaics_tiles_onto_grid(tmp_path):
    """Two adjacent geographic tiles with nodata are joined and resampled by map coordinates."""
    import rasterio
    from rasterio.crs import CRS
    from rasterio.transform import from_origin
    from src.pipeline.depth import load_dem

    for i, (lon0, value) in enumerate([(22.0, 10.0), (22.1, 20.0)]):
        data = np.full((100, 100), value, dtype=np.float32)
        data[0, 0] = -9999.0
        with rasterio.open(tmp_path / f"t{i}.tif", "w", driver="GTiff", width=100, height=100, count=1,
                           dtype="float32", crs=CRS.from_epsg(4326), nodata=-9999.0,
                           transform=from_origin(lon0, 39.6, 0.001, 0.001)) as dst:
            dst.write(data, 1)
    # a UTM 34N grid straddling the tile seam at 22.1 E, 39.55 N
    from rasterio.warp import transform as tr
    x, y = tr(CRS.from_epsg(4326), CRS.from_epsg(32634), [22.1], [39.55])
    profile = {"crs": CRS.from_epsg(32634), "transform": from_origin(round(x[0]) - 1000, round(y[0]) + 1000, 20, 20),
               "width": 100, "height": 100}
    cfg = {"depth": {"primary_dem": "test", "dem_dirs": {"test": str(tmp_path)}}}
    dem = load_dem(cfg, profile)
    assert np.isfinite(dem).all()
    assert np.nanmin(dem) == pytest.approx(10.0) and np.nanmax(dem) == pytest.approx(20.0)
    assert np.allclose(dem[:, :40], 10.0) and np.allclose(dem[:, 60:], 20.0)


def test_flexth_configured_source_and_units():
    from src.pipeline.flexth import configured_source, depth_metres
    src = "x = 1\n" r"input_dir  = Path(r'E:\a\input' )" "\n" r"output_dir = Path(r'E:\a\output' )" "\n"
    out = configured_source(src, r"C:\in", r"C:\out")
    assert r"input_dir  = Path(r'C:\in')" in out and r"output_dir = Path(r'C:\out')" in out
    with pytest.raises(RuntimeError):
        configured_source("nothing here", "a", "b")
    d = depth_metres(np.array([[0, 150, 9999]], dtype=np.float32))
    assert np.isnan(d[0, 0]) and d[0, 1] == pytest.approx(1.5) and np.isnan(d[0, 2])


def test_builtup_mask_buffers_buildings(monkeypatch):
    import geopandas as gpd
    from rasterio.crs import CRS
    from rasterio.transform import from_origin
    from shapely.geometry import box

    import src.pipeline.exposure as exposure
    import src.pipeline.grid as grid
    from src.pipeline.flexth import builtup_mask

    profile = {"crs": CRS.from_epsg(32634), "transform": from_origin(0, 400, 20, 20), "width": 20, "height": 20}
    monkeypatch.setattr(grid, "analysis_grid", lambda cfg: profile)
    b = gpd.GeoDataFrame(geometry=[box(195, 195, 205, 205)], crs=32634)   # one house at the grid centre
    monkeypatch.setattr(exposure, "load_buildings", lambda cfg, crs: b)
    m = builtup_mask({"processing": {"spacing": 20}}, buffer_m=40)
    rows, cols = np.where(m)
    assert m[9:11, 9:11].all()                       # cells the house touches
    assert rows.min() == 7 and rows.max() == 12      # 2 cells (40 m) either side
    assert not m[0, 0] and not m[9, 4]
