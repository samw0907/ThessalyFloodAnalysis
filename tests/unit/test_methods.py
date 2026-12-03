import numpy as np

from src.pipeline.methods import (building_density_mask, calibration_ratios, circular_kernel, circular_mean,
                                  combine_gfm, finalise, unspider_ratio)


def test_circular_kernel_matches_grass_definition():
    # GRASS r.neighbors -c: cells with dx^2 + dy^2 <= (size // 2)^2
    assert circular_kernel(5).sum() == 13
    assert circular_kernel(11).sum() == 81
    assert circular_kernel(1).sum() == 1


def test_unspider_ratio_rule():
    pre = np.full((20, 20), -10.0, dtype=np.float32)
    post = pre.copy()
    post[5:15, 5:15] = -15.0          # 50 % more negative: flooded
    post[0:3, 0:3] = -11.0            # 10 % more negative: not flooded
    flood = unspider_ratio(pre, post, window=1) > 1.25
    assert flood[5:15, 5:15].all() and not flood[0:3, 0:3].any() and flood.sum() == 100


def test_unspider_ratio_undefined_for_non_negative_pre():
    pre = np.full((5, 5), 2.0, dtype=np.float32)   # bright target, positive dB
    post = np.full((5, 5), 3.0, dtype=np.float32)  # ratio 1.5 but brighter
    assert np.isnan(unspider_ratio(pre, post, window=1)).all()


def test_circular_mean_ignores_nan():
    v = np.array([[1.0, 3.0, np.nan]], dtype=np.float32)
    out = circular_mean(v, 3)
    assert out[0, 0] == 2.0 and out[0, 1] == 2.0 and np.isnan(out[0, 2])


def test_finalise_masks_and_sieves():
    raw = np.zeros((20, 20), bool)
    raw[0:10, 0:10] = True             # 100 px patch
    raw[15, 15] = True                 # 1 px speck
    excluded = np.zeros_like(raw)
    excluded[0:10, 0:5] = True
    out = finalise(raw, excluded, min_px=12)
    assert out.sum() == 50 and out[15, 15] == 0


def test_building_density_mask():
    touched = np.zeros((30, 30), bool)
    touched[5:10, 5:10] = True          # dense block of buildings
    touched[25, 25] = True              # isolated farm building
    m = building_density_mask(touched, window=5, min_share=0.15)
    assert m[7, 7] and m[4, 7]          # block and its immediate edge
    assert not m[25, 25]                # 1 of 13 window cells < 15 %
    assert not m[20, 5]


def test_calibration_ratios_inclusive():
    r = calibration_ratios([1.05, 2.0, 0.05])
    assert r[0] == 1.05 and r[-1] == 2.0 and len(r) == 20


def test_combine_gfm():
    a = np.array([[1, 0, np.nan]], dtype=np.float32)
    b = np.array([[np.nan, 1, np.nan]], dtype=np.float32)
    flood, observed = combine_gfm([a, b])
    assert flood.tolist() == [[True, True, False]]
    assert observed.tolist() == [[True, True, False]]
