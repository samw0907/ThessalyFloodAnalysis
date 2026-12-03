import pytest

from src.pipeline.download import bbox_coverage, pass_filter, product_footprint, select_frames
from shapely.geometry import box

BBOX = (22.0, 39.0, 23.0, 40.0)


def _product(name_time, datatake, lon0, lat0, lon1, lat1):
    """Minimal CDSE product record with a rectangular footprint."""
    poly = box(lon0, lat0, lon1, lat1).wkt
    return {
        "Name": f"S1A_IW_GRDH_1SDV_{name_time}_{name_time}_050049_{datatake}_ABCD.SAFE",
        "Footprint": f"geography'SRID=4326;{poly}'",
        "ContentDate": {"Start": name_time},
    }


def test_footprint_parsed_from_odata_string():
    p = _product("20230826T162411", "0605A9", 22.0, 39.0, 22.5, 39.5)
    assert product_footprint(p).equals(box(22.0, 39.0, 22.5, 39.5))


def test_bbox_coverage_fraction():
    assert bbox_coverage(box(22.0, 39.0, 22.5, 40.0), BBOX) == pytest.approx(0.5)


def test_area_split_across_two_frames_keeps_both_in_time_order():
    """The study area straddles a frame boundary: both frames are needed."""
    south = _product("20230826T162411", "0605A9", 21.0, 38.0, 24.0, 39.4)
    north = _product("20230826T162436", "0605A9", 21.0, 39.4, 24.0, 41.0)
    frames, cov = select_frames([north, south], BBOX)
    assert [f["Name"] for f in frames] == [south["Name"], north["Name"]]
    assert cov == pytest.approx(1.0)


def test_frames_below_min_coverage_are_dropped():
    main = _product("20230826T162411", "0605A9", 21.0, 38.0, 24.0, 39.995)
    sliver = _product("20230826T162436", "0605A9", 21.0, 39.995, 24.0, 41.0)
    frames, cov = select_frames([main, sliver], BBOX, min_coverage=0.01)
    assert len(frames) == 1 and frames[0] is main
    assert cov == pytest.approx(0.995)


def test_frames_from_different_datatakes_rejected():
    a = _product("20230826T162411", "0605A9", 21.0, 38.0, 24.0, 39.5)
    b = _product("20230826T162436", "0605B0", 21.0, 39.5, 24.0, 41.0)
    with pytest.raises(RuntimeError):
        select_frames([a, b], BBOX)


def test_pass_filter_constrains_track_and_day():
    f = pass_filter(BBOX, "2023-09-07", 102, "IW_GRDH_1S")
    assert "relativeOrbitNumber" in f and "Value eq 102" in f
    assert "gt 2023-09-07T00:00:00.000Z" in f and "lt 2023-09-08T00:00:00.000Z" in f


class _FakeResponse:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, chunk_size):
        yield self._body


def _run_fetch(monkeypatch, tmp_path, existing, status, body):
    from src.pipeline import download
    part = tmp_path / "scene.zip.part"
    part.write_bytes(existing)
    seen = {}

    def fake_get(url, headers, stream, timeout):
        seen.update(headers)
        return _FakeResponse(status, body)

    monkeypatch.setattr(download.requests, "get", fake_get)
    download._fetch_to_part("http://x", str(part), "token")
    return part.read_bytes(), seen


def test_retry_overwrites_partial_file(monkeypatch, tmp_path):
    """CDSE has no Range support: a retry must rewrite the .part file, not append."""
    data, headers = _run_fetch(monkeypatch, tmp_path, b"abc", 200, b"abcdef")
    assert "Range" not in headers
    assert data == b"abcdef"
