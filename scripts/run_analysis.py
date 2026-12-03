# scripts/run_analysis.py
# Per-pair analysis: slope mask (once) -> change detection + Otsu flood map ->
# validation against the pair's EMS references. Pairs whose RTC inputs are not
# yet available are skipped.
# Run from the project root: python scripts/run_analysis.py [pair names...]
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.composite import find_rtc_file  # noqa: E402
from src.pipeline.change import run_pair_change_detection  # noqa: E402
from src.pipeline.validate import run_pair_validation  # noqa: E402


def inputs_ready(config, pair):
    try:
        for date in (pair["pre"], pair["post"]):
            for pol in config["processing"]["polarizations"]:
                find_rtc_file(config["paths"]["rtc_output"], date, pol)
        return True
    except (FileNotFoundError, OSError):
        return False


def main():
    config = load_config()
    pairs = [get_pair(config, n) for n in sys.argv[1:]] or config["pairs"]

    slope_path = config["terrain"]["slope_mask"]
    if not os.path.exists(slope_path):
        from src.pipeline.terrain import build_slope_mask
        print("Building slope mask on the analysis grid...")
        build_slope_mask(config)

    results = []
    for pair in pairs:
        if not inputs_ready(config, pair):
            print(f"[{pair['name']}] RTC inputs not available yet; skipping")
            continue
        run_pair_change_detection(config, pair)
        results.append(run_pair_validation(config, pair))

    print("\n" + "=" * 78)
    print(f"{'pair':10s} {'Otsu dB':>8s} {'IoU':>6s} {'P':>6s} {'R':>6s} | {'cal dB':>7s} {'IoU':>6s}  refs")
    for s in results:
        o, c = s["otsu"], s["calibrated_best_case"]
        print(f"{s['pair']:10s} {o['threshold_db']:8.2f} {o['pooled']['iou']:6.3f} "
              f"{o['pooled']['precision']:6.3f} {o['pooled']['recall']:6.3f} | "
              f"{c['threshold_db']:7.2f} {c['pooled']['iou']:6.3f}  "
              f"{'independent' if s['references_independent'] else 'same-image (consistency)'}")


if __name__ == "__main__":
    main()
