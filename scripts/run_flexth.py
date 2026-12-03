# scripts/run_flexth.py
# FLEXTH water depth for the main method's flood map on each date in
# method.depth_pairs, in two runs: depth inside the radar-detected flood only
# (flexth_observed, used for the depth-method comparison) and with water
# spread into built-up areas (flexth_builtup, used for exposure and products).
# Run from the project root: python scripts/run_flexth.py
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.flexth import RUNS, run_depth  # noqa: E402


def main():
    config = load_config()
    for name in config["method"]["depth_pairs"]:
        for run in RUNS:
            s = run_depth(config, get_pair(config, name), run)
            print(f"[{name}] {run}: observed {s['observed_ha']:,.0f} ha (median "
                  f"{s['depth_observed'].get('median_m')} m), inferred {s['inferred_ha']:,.0f} ha", flush=True)


if __name__ == "__main__":
    main()
