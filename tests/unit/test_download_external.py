from scripts.download_external import bbox_quadkeys, one_degree_tiles, quadkey, safe_member


def test_one_degree_tiles_cover_bbox():
    assert one_degree_tiles([21.74, 39.16, 22.93, 39.95]) == ["N39E021", "N39E022"]


def test_quadkeys_match_downloaded_microsoft_tiles():
    keys = bbox_quadkeys([21.74, 39.16, 22.93, 39.95])
    assert keys == {"122011112", "122011113", "122011130", "122011131", "122011132", "122011133",
                    "122100002", "122100020", "122100022"}
    assert quadkey(39.5, 22.0) in keys


def test_safe_member():
    assert safe_member("N39E021_FABDEM_V1-2.tif")
    assert not safe_member("../evil.tif") and not safe_member("dir/file.tif")
