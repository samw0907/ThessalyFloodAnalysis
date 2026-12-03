# src/pipeline/composite.py
"""Locate gamma0 RTC GeoTIFFs written by pyroSAR/SNAP for an acquisition date."""
import os


def find_rtc_file(rtc_dir, date_str, polarisation):
    """
    Path of the gamma0 RTC GeoTIFF for a date ('YYYY-MM-DD' or 'YYYYMMDD')
    and polarisation in rtc_dir. Raises FileNotFoundError if absent.
    """
    date_compact = date_str.replace("-", "")[:8]
    matches = sorted(
        f for f in os.listdir(rtc_dir)
        if date_compact in f and polarisation in f and f.endswith(".tif") and "gamma0-rtc" in f
    )
    if not matches:
        raise FileNotFoundError(f"No RTC file found for {date_str} {polarisation} in {rtc_dir}")
    if len(matches) > 1:
        print(f"  Warning: multiple matches for {date_str} {polarisation}, using first: {matches[0]}")
    return os.path.join(rtc_dir, matches[0])
