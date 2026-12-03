# scripts/prepare_terrain.py
# Build the slope mask (slope > terrain.slope_threshold_deg) on the analysis
# grid from SNAP-cached SRTM 1-arc-second tiles. SNAP caches the tiles the
# first time it geocodes a scene over the area. run_analysis.py runs this
# automatically if the mask is missing.
# Run from the project root: python scripts/prepare_terrain.py
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.pipeline.terrain import build_slope_mask  # noqa: E402
from src.utils.config import load_config  # noqa: E402

config = load_config()
print("Building slope mask from SRTM tiles...")
build_slope_mask(config)
print("Done.")
