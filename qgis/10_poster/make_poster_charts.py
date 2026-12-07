"""Poster charts (dark theme, Tahoma) from the QGIS results.

Outputs (300 dpi PNG, black background) in this folder:
  chart_buildings_20230907.png   flooded buildings by depth band, radar-detected vs inferred
  chart_timeline.png             Sentinel-1 passes and EMS reference images
  chart_timeline_areas.png       the same, with the flooded area detected on each date

Sizes are the printed size on the A1 poster; change WIDTH_MM / HEIGHT_MM and rerun.
"""
from datetime import datetime
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pyogrio
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

HERE = Path(__file__).parent
PROJECT = HERE.parent
MM = 1 / 25.4

plt.rcParams.update({
    "font.family": "Tahoma",
    "font.size": 15,
    "text.color": "white",
    "axes.labelcolor": "#d0d0d0",
    "axes.edgecolor": "#808080",
    "xtick.color": "#d0d0d0",
    "ytick.color": "#d0d0d0",
    "figure.facecolor": "black",
    "axes.facecolor": "black",
    "savefig.facecolor": "black",
})
GRID = "#3a3a3a"
MUTED = "#a0a0a0"

# Same colours as the map's building symbols (shallow -> deep).
BANDS = ["< 0.6 m", "0.6-1.5 m", "1.5-2.4 m", "> 2.4 m"]
BAND_COLOURS = ["#ffffb2", "#fecc5c", "#fd8d3c", "#e31a1c"]
S1_BLUE = "#5aa9f0"
EMS_ORANGE = "#f28e2b"


def buildings_chart(width_mm=260, height_mm=150):
    t = pyogrio.read_dataframe(PROJECT / "08_exposure" / "exposure_20230907.gpkg")
    obs = np.array([int(t[(t.band == b) & (t.source == "observed")]["count"].sum()) for b in BANDS])
    inf = np.array([int(t[(t.band == b) & (t.source == "inferred")]["count"].sum()) for b in BANDS])
    tot = obs + inf

    fig, ax = plt.subplots(figsize=(width_mm * MM, height_mm * MM), layout="constrained")
    x = np.arange(len(BANDS))
    for xi, o, i, c in zip(x, obs, inf, BAND_COLOURS):
        ax.bar(xi, o, width=0.62, color=c, edgecolor=c)
        ax.bar(xi, i, width=0.62, bottom=o, color=c, alpha=0.45, edgecolor=c, linewidth=1.2)
    ymax = tot.max() * 1.15
    for xi, o, i in zip(x, obs, inf):
        ax.text(xi, o + i + ymax * 0.02, f"{o + i:,}", ha="center", fontsize=17, fontweight="bold")
    ax.set_ylim(0, ymax)
    ax.set_xticks(x, BANDS)
    ax.set_xlabel("Estimated water depth at building")
    ax.set_ylabel("Flooded buildings")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(axis="x", length=0)
    ax.legend(handles=[Patch(fc="#d0d0d0", ec="#d0d0d0", label=f"Detected by radar ({obs.sum():,})"),
                       Patch(fc=(0.82, 0.82, 0.82, 0.45), ec="#d0d0d0",
                             label=f"Inferred in built-up areas ({inf.sum():,})")],
              loc="upper right", frameon=False)
    out = HERE / "chart_buildings_20230907.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out, tot.sum(), obs.sum(), inf.sum()


S1 = [  # (time UTC, track, role)
    ("2023-08-25T04:39", 80, "pre"), ("2023-08-26T16:24", 102, "pre"), ("2023-08-31T16:32", 175, "pre"),
    ("2023-09-06T04:39", 80, "post"), ("2023-09-07T16:24", 102, "post"), ("2023-09-12T16:32", 175, "post"),
    ("2023-09-18T04:39", 80, "post"), ("2023-09-19T16:24", 102, "post"),
]
EMS = [  # (image time UTC, sensor, independent)
    ("2023-09-06T04:39", "Sentinel-1", False), ("2023-09-07T16:25", "Sentinel-1", False),
    ("2023-09-12T08:54", "SPOT-6/7", True), ("2023-09-18T10:08", "WorldView-2", True),
    ("2023-09-19T09:30", "WorldView-2", True),
]
FLOOD_FILES = {"2023-09-06": "f0906", "2023-09-07": "f0907", "2023-09-12": "f0912",
               "2023-09-18": "f0918", "2023-09-19": "f0919"}


def flooded_km2():
    import rasterio
    out = {}
    for day, name in FLOOD_FILES.items():
        with rasterio.open(PROJECT / "09_timeseries" / f"{name}.tif") as r:
            out[day] = (r.read(1) == 1).sum() * 400 / 1e6
    return out


def timeline_chart(with_areas, width_mm=520, height_mm=130):
    areas = flooded_km2() if with_areas else {}
    fig, ax = plt.subplots(figsize=(width_mm * MM, height_mm * MM), layout="constrained")
    ax.axvspan(datetime(2023, 9, 4), datetime(2023, 9, 7, 23), color="#262626", lw=0)
    ax.text(datetime(2023, 9, 4, 4), 2.85, "Storm Daniel rainfall (4–7 Sep)", fontsize=13, color=MUTED, va="top")

    prev = None
    for t, trk, role in S1:
        tt = datetime.fromisoformat(t)
        ax.plot(tt, 1.6, "o", ms=14, color=S1_BLUE if role == "post" else "black", mec=S1_BLUE, mew=2.2)
        high = prev is not None and (tt - prev).total_seconds() < 1.5 * 86400
        label = f"{tt:%d %b}\ntrack {trk}"
        ax.text(tt, 2.25 if high else 1.85, label, ha="center", fontsize=12.5)
        prev = None if high else tt
        if role == "post" and tt.strftime("%Y-%m-%d") in areas:
            ax.text(tt, 1.33, f"{areas[tt.strftime('%Y-%m-%d')]:,.0f} km²", ha="center", va="top",
                    fontsize=13, fontweight="bold", color=S1_BLUE)

    last = None
    for t, sensor, indep in EMS:
        tt = datetime.fromisoformat(t)
        ax.plot(tt, 0.55, "s", ms=12, color=EMS_ORANGE if indep else "black", mec=EMS_ORANGE, mew=2.2)
        low = last is not None and (tt - last).total_seconds() < 1.5 * 86400
        ax.text(tt, -0.25 if low else 0.25, f"{tt:%d %b}\n{sensor}", ha="center", va="top", fontsize=12.5)
        last = tt

    ax.set_yticks([1.6, 0.55], ["Sentinel-1", "EMS reference"])
    ax.set_ylim(-0.95, 3.0)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    ax.set_xlim(datetime(2023, 8, 23), datetime(2023, 9, 21))
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=15)
    ax.grid(axis="x", color=GRID, lw=0.8)
    handles = [Line2D([], [], marker="o", ls="", color=S1_BLUE, ms=11, label="Flood image"),
               Line2D([], [], marker="o", ls="", mfc="black", mec=S1_BLUE, mew=2, ms=11, label="Pre-flood image"),
               Line2D([], [], marker="s", ls="", color=EMS_ORANGE, ms=10, label="Independent optical reference"),
               Line2D([], [], marker="s", ls="", mfc="black", mec=EMS_ORANGE, mew=2, ms=10,
                      label="Reference from the same Sentinel-1 image")]
    if with_areas:
        handles.append(Line2D([], [], ls="", label="km²: flooded area detected"))
    ax.legend(handles=handles, loc="upper center", ncol=len(handles), frameon=False,
              bbox_to_anchor=(0.5, -0.12), fontsize=13)
    out = HERE / ("chart_timeline_areas.png" if with_areas else "chart_timeline.png")
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out, areas


def buildings_chart_v2(width_mm=260, height_mm=150):
    """Inferred part in the solid band colour (as the map dots); radar-detected part in Sentinel-1 blue."""
    t = pyogrio.read_dataframe(PROJECT / "08_exposure" / "exposure_20230907.gpkg")
    obs = np.array([int(t[(t.band == b) & (t.source == "observed")]["count"].sum()) for b in BANDS])
    inf = np.array([int(t[(t.band == b) & (t.source == "inferred")]["count"].sum()) for b in BANDS])
    tot = obs + inf

    fig, ax = plt.subplots(figsize=(width_mm * MM, height_mm * MM), layout="constrained")
    x = np.arange(len(BANDS))
    for xi, o, i, c in zip(x, obs, inf, BAND_COLOURS):
        ax.bar(xi, o, width=0.62, color=S1_BLUE)
        ax.bar(xi, i, width=0.62, bottom=o, color=c, edgecolor="black", linewidth=1.5)
    ymax = tot.max() * 1.15
    for xi, o, i in zip(x, obs, inf):
        ax.text(xi, o + i + ymax * 0.02, f"{o + i:,}", ha="center", fontsize=17, fontweight="bold")
    ax.set_ylim(0, ymax)
    ax.set_xticks(x, BANDS)
    ax.set_xlabel("Estimated water depth at building")
    ax.set_ylabel("Flooded buildings")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(axis="x", length=0)
    ax.legend(handles=[Patch(fc=S1_BLUE, label=f"Detected by radar ({obs.sum():,})"),
                       Patch(fc=BAND_COLOURS[1], label=f"Inferred in built-up areas ({inf.sum():,}),\n"
                                                       "coloured by depth band")],
              loc="upper right", frameon=False)
    out = HERE / "chart_buildings_20230907_v2.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


if __name__ == "__main__":
    print(buildings_chart())
    print(buildings_chart_v2())
    print(timeline_chart(False))
    print(timeline_chart(True))
