import numpy as np
import pytest
from src.pipeline.validate import compute_metrics


def test_compute_metrics_perfect_prediction():
    pred = np.array([[1, 1, 0], [0, 1, 0]], dtype=np.uint8)
    ref = pred.copy()
    m = compute_metrics(pred, ref)
    assert m["iou"] == 1.0
    assert m["precision"] == 1.0
    assert m["recall"] == 1.0
    assert m["f1"] == 1.0


def test_compute_metrics_no_overlap():
    pred = np.array([[1, 0], [0, 0]], dtype=np.uint8)
    ref = np.array([[0, 1], [0, 0]], dtype=np.uint8)
    m = compute_metrics(pred, ref)
    assert m["iou"] == 0.0
    assert m["precision"] == 0.0
    assert m["recall"] == 0.0


def test_compute_metrics_known_values():
    # TP=1 (top-left), FP=1 (top-right), FN=1 (bottom-left)
    pred = np.array([[1, 1], [0, 0]], dtype=np.uint8)
    ref = np.array([[1, 0], [1, 0]], dtype=np.uint8)
    m = compute_metrics(pred, ref)
    assert m["iou"] == pytest.approx(1 / 3, abs=0.001)
    assert m["precision"] == pytest.approx(0.5, abs=0.001)
    assert m["recall"] == pytest.approx(0.5, abs=0.001)
    assert m["f1"] == pytest.approx(0.5, abs=0.001)
    assert m["tp"] == 1
    assert m["fp"] == 1
    assert m["fn"] == 1


def test_compute_metrics_empty_prediction():
    pred = np.zeros((10, 10), dtype=np.uint8)
    ref = np.ones((10, 10), dtype=np.uint8)
    m = compute_metrics(pred, ref)
    assert m["iou"] == 0.0
    assert m["recall"] == 0.0
    assert m["precision"] == 0.0


def test_compute_metrics_empty_reference():
    pred = np.ones((10, 10), dtype=np.uint8)
    ref = np.zeros((10, 10), dtype=np.uint8)
    m = compute_metrics(pred, ref)
    assert m["iou"] == 0.0
    assert m["precision"] == 0.0


def test_compute_metrics_area_ha():
    # 20m pixels → 400m² = 0.04 ha each
    pred = np.zeros((5, 5), dtype=np.uint8)
    ref = np.zeros((5, 5), dtype=np.uint8)
    pred[0, :] = 1  # 5 FP
    pred[1, :] = 1  # 5 TP
    ref[1, :] = 1   # 5 TP
    ref[2, :] = 1   # 5 FN
    m = compute_metrics(pred, ref)
    # detected = TP + FP = 10 pixels × 0.04 ha = 0.4 ha
    assert m["detected_area_ha"] == pytest.approx(0.4, abs=0.001)
    # reference = TP + FN = 10 pixels × 0.04 ha = 0.4 ha
    assert m["reference_area_ha"] == pytest.approx(0.4, abs=0.001)


def test_compute_metrics_respects_evaluation_mask():
    # FP outside the evaluation mask must not be counted
    pred = np.array([[1, 1, 1]], dtype=np.uint8)
    ref = np.array([[1, 0, 0]], dtype=np.uint8)
    mask = np.array([[True, True, False]])
    m = compute_metrics(pred, ref, eval_mask=mask)
    assert m["tp"] == 1 and m["fp"] == 1
    assert m["iou"] == pytest.approx(0.5, abs=0.001)


def test_otsu_threshold_separates_two_populations():
    from src.pipeline.validate import otsu_threshold
    rng = np.random.default_rng(0)
    low, high = rng.normal(1.0, 0.5, 5000), rng.normal(9.0, 1.0, 2000)
    t = otsu_threshold(np.concatenate([low, high]))
    # Any value in the gap between the populations is a valid Otsu split
    assert np.mean(low > t) < 0.01
    assert np.mean(high < t) < 0.01


def test_load_reference_drops_flood_traces(tmp_path):
    import geopandas as gpd
    from shapely.geometry import box
    from src.pipeline.validate import load_reference
    gdf = gpd.GeoDataFrame(
        {"event_type": ["5-Flood", "5-Flood"], "notation": ["Flooded area", "Flood trace"]},
        geometry=[box(0, 0, 1, 1), box(2, 2, 3, 3)], crs="EPSG:4326")
    path = tmp_path / "ref.gpkg"
    gdf.to_file(path)
    out = load_reference(str(path), "EPSG:32632")
    assert len(out) == 1
    assert out.iloc[0]["notation"] == "Flooded area"


def _grid10():
    from rasterio.transform import from_origin
    return {"crs": "EPSG:32634", "transform": from_origin(0, 100, 10, 10), "width": 10, "height": 10}


def test_evaluation_mask_is_aoi_minus_not_analysed(tmp_path):
    import geopandas as gpd
    from shapely.geometry import box
    from src.pipeline.validate import evaluation_mask
    aoi = gpd.GeoDataFrame(geometry=[box(0, 0, 100, 50)], crs="EPSG:32634")   # bottom half
    fp = gpd.GeoDataFrame({"obj_type": ["Image Footprint", "Not Analysed - No data", "Not Analysed"]},
                          geometry=[box(0, 0, 100, 100), box(0, 0, 20, 50), box(80, 0, 100, 50)],
                          crs="EPSG:32634")
    aoi.to_file(tmp_path / "aoi.gpkg")
    fp.to_file(tmp_path / "fp.gpkg")
    mask, na_frac = evaluation_mask(str(tmp_path / "aoi.gpkg"), str(tmp_path / "fp.gpkg"),
                                    _grid10(), "EPSG:32634")
    assert mask[:5].sum() == 0                      # outside the AOI
    assert mask[5:, 2:8].all()                      # analysed part of the AOI
    assert not mask[5:, :2].any() and not mask[5:, 8:].any()  # cloud / no-data removed
    assert na_frac == pytest.approx(0.4)


def test_pool_metrics_sums_confusion_counts():
    from src.pipeline.validate import metrics_from_counts, pool_metrics
    a = metrics_from_counts(10, 0, 10, 80)
    b = metrics_from_counts(30, 10, 0, 60)
    pooled = pool_metrics([a, b])
    assert pooled["tp"] == 40 and pooled["fp"] == 10 and pooled["fn"] == 10
    assert pooled["iou"] == pytest.approx(40 / 60, abs=0.001)


def test_flood_trace_share_of_false_positives():
    from src.pipeline.validate import flood_trace_share
    pred = np.zeros((10, 10), dtype=np.uint8)
    pred[:, :4] = 1                                  # 40 px detected
    ref = {"spec": {"name": "r"}, "raster": np.zeros((10, 10), dtype=np.uint8),
           "trace": np.zeros((10, 10), dtype=bool), "eval": np.ones((10, 10), dtype=bool)}
    ref["raster"][:, :2] = 1                         # 20 px true positive, 20 px false positive
    ref["trace"][:, 2:3] = True                      # 10 of the false positives are on flood trace
    out = flood_trace_share(pred, [ref], pixel_ha=1.0)["r"]
    assert out["false_positive_ha"] == 20 and out["on_flood_trace_ha"] == 10
    assert out["share"] == pytest.approx(0.5)


def test_classify_respects_exclusions_and_mmu():
    from src.pipeline.change import classify
    metric = np.zeros((20, 20), dtype=np.float32)
    metric[2:8, 2:8] = 10.0                          # 36 px patch
    metric[15, 15] = 10.0                            # isolated pixel
    excluded = np.zeros((20, 20), dtype=bool)
    excluded[2:8, 2:4] = True                        # permanent water inside the patch
    mask = classify(metric, 3.0, excluded, min_pixels=12)
    assert mask[2:8, 4:8].all() and not mask[2:8, 2:4].any()
    assert mask[15, 15] == 0
