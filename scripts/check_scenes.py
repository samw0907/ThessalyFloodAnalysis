# scripts/check_scenes.py
# Check Sentinel-1 availability and frame coverage on the Copernicus Data Space
# catalogue for every pass the configured pairs need. Catalogue search needs
# no credentials. Run from the project root: python scripts/check_scenes.py
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.utils.config import load_config, get_passes  # noqa: E402
from src.pipeline.download import search_pass, product_footprint, bbox_coverage  # noqa: E402


def main():
    config = load_config()
    bbox = config["study_area"]["processing_bbox"]
    print(f"Processing bbox: {bbox}\n")
    ok = True
    for p in get_passes(config):
        frames, cov = search_pass(bbox, p["date"], p["track"], config)
        status = "OK" if frames else "MISSING"
        ok &= bool(frames)
        print(f"[{status:7s}] {p['date']} track {p['track']:3d}: "
              f"{len(frames)} frame(s), {cov:.1%} of bbox")
        for f in frames:
            print(f"            {f['Name']}  "
                  f"({bbox_coverage(product_footprint(f), bbox):.1%}, "
                  f"{f.get('ContentLength', 0) / 2**30:.2f} GB)")
    print("\nAll passes available." if ok else "\nSome passes are missing; check the config.")


if __name__ == "__main__":
    main()
