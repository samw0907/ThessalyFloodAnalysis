import numpy as np

from src.pipeline.methods import circular_mean, combine_gfm, finalise, post_otsu_flood, unspider_flood


def test_unspider_ratio_rule():
    pre = np.full((20, 20), -10.0, dtype=np.float32)
    post = pre.copy()
    post[5:15, 5:15] = -15.0          # 50 % more negative: flooded
    post[0:3, 0:3] = -11.0            # 10 % more negative: not flooded
    flood = unspider_flood(pre, post, smooth_radius_px=0)
    assert flood[5:15, 5:15].all()
    assert not flood[0:3, 0:3].any()
    assert flood.sum() == 100


def test_unspider_ignores_non_negative_pre():
    pre = np.full((5, 5), 2.0, dtype=np.float32)   # bright target, positive dB
    post = np.full((5, 5), 3.0, dtype=np.float32)  # ratio 1.5 but brighter
    assert not unspider_flood(pre, post, smooth_radius_px=0).any()


def test_circular_mean_ignores_nan():
    v = np.array([[1.0, 3.0, np.nan]], dtype=np.float32)
    out = circular_mean(v, 1)
    assert out[0, 0] == 2.0 and out[0, 1] == 2.0 and np.isnan(out[0, 2])


def test_post_otsu_dark_is_water():
    rng = np.random.default_rng(0)
    post = rng.normal(-8, 1, (100, 100)).astype(np.float32)
    post[:30] = rng.normal(-22, 1, (30, 100))
    flood, t = post_otsu_flood(post, np.zeros_like(post, dtype=bool))
    assert -20 < t < -10
    assert flood[:30].mean() > 0.99 and flood[30:].mean() < 0.01


def test_finalise_masks_and_sieves():
    raw = np.zeros((20, 20), bool)
    raw[0:10, 0:10] = True             # 100 px patch
    raw[15, 15] = True                 # 1 px speck
    excluded = np.zeros_like(raw)
    excluded[0:10, 0:5] = True
    out = finalise(raw, excluded, min_px=12)
    assert out.sum() == 50 and out[15, 15] == 0


def test_combine_gfm():
    a = np.array([[1, 0, np.nan]], dtype=np.float32)
    b = np.array([[np.nan, 1, np.nan]], dtype=np.float32)
    flood, observed = combine_gfm([a, b])
    assert flood.tolist() == [[True, True, False]]
    assert observed.tolist() == [[True, True, False]]


def test_building_density_mask():
    from src.pipeline.methods import building_density_mask
    touched = np.zeros((30, 30), bool)
    touched[5:10, 5:10] = True          # dense block of buildings
    touched[25, 25] = True              # isolated farm building
    m = building_density_mask(touched, radius_px=2, min_share=0.15)
    assert m[7, 7] and m[4, 7]          # block and its immediate edge
    assert not m[25, 25]                # one building: 1/13 of the window < 15 %
    assert not m[20, 5]
