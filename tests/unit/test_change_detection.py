import os

import numpy as np
import pytest

from src.pipeline.change import decrease_metric, find_rtc_file, remove_small_patches


def test_decrease_metric_ignores_increases():
    dvv = np.array([-3.0, 2.0, -4.0, np.nan])
    dvh = np.array([-4.0, 5.0, 0.0, -1.0])
    out = decrease_metric(dvv, dvh)
    assert out[0] == pytest.approx(5.0)          # sqrt(9 + 16)
    assert out[1] == 0.0                          # both increased
    assert out[2] == pytest.approx(4.0)
    assert np.isnan(out[3])


def test_remove_small_patches():
    m = np.zeros((20, 20), np.uint8)
    m[0:5, 0:5] = 1                               # 25 px kept
    m[10, 10] = 1                                 # isolated pixel removed
    out = remove_small_patches(m, 12)
    assert out[0:5, 0:5].all() and out[10, 10] == 0


def test_find_rtc_file(tmp_path):
    for name in ["S1A__IW___D_20230510T051945_VV_gamma0-rtc_db.tif",
                 "S1A__IW___D_20230510T051945_VH_gamma0-rtc_db.tif",
                 "S1A__IW___D_20230510T051945_VV_localIncidenceAngle.tif"]:
        open(os.path.join(tmp_path, name), "w").close()
    assert find_rtc_file(str(tmp_path), "2023-05-10", "VV").endswith("_VV_gamma0-rtc_db.tif")
    assert find_rtc_file(str(tmp_path), "20230510", "VH").endswith("_VH_gamma0-rtc_db.tif")
    with pytest.raises(FileNotFoundError):
        find_rtc_file(str(tmp_path), "2023-05-11", "VV")
