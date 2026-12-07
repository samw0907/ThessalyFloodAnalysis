"""Poster tables and key-number tiles (dark theme, Tahoma), computed from the QGIS results.

Outputs (300 dpi PNG, black background) in this folder:
  table_validation.png    IoU / precision / recall per EMS area, 12 Sep
  table_exposure.png      flooded buildings by depth band, radar-detected vs inferred, 7 Sep
  key_numbers.png         four headline numbers as tiles

Width is the printed width on the A1 poster (height fits the content; printed sizes are reported). Place each PNG in the layout at exactly this
size (Item Properties > Size) so the text prints at the intended point size.
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pyogrio
import rasterio
from matplotlib.patches import Rectangle

HERE = Path(__file__).parent
PROJECT = HERE.parent
MM = 1 / 25.4
PT_MM = 25.4 / 72  # 1 pt in mm

plt.rcParams.update({"font.family": "Tahoma", "text.color": "white",
                     "figure.facecolor": "black", "savefig.facecolor": "black"})
HEAD = "#a0a0a0"
RULE = "#5a5a5a"
S1_BLUE = "#5aa9f0"
BANDS = ["< 0.6 m", "0.6-1.5 m", "1.5-2.4 m", "> 2.4 m"]
BAND_COLOURS = ["#ffffb2", "#fecc5c", "#fd8d3c", "#e31a1c"]
FONT = 18  # body size in pt at print size


def fit_height(fig, ax, w_mm, bottom_mm):
    """Shrink the figure to the drawn content so 1 data unit stays 1 mm."""
    h = bottom_mm + 2
    fig.set_size_inches(w_mm * MM, h * MM)
    ax.set_ylim(h, 0)
    return h


def canvas(w_mm, h_mm):
    """Figure whose data coordinates are millimetres, origin top-left."""
    fig = plt.figure(figsize=(w_mm * MM, h_mm * MM))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w_mm)
    ax.set_ylim(h_mm, 0)
    ax.axis("off")
    return fig, ax


def draw_table(ax, w_mm, header, rows, col_x, align, bold_last=True, swatches=None, top=2.0):
    """header: list of strings (may contain \\n); rows: list of lists of strings.
    col_x: column anchor in mm (left edge for 'left', right edge for 'right')."""
    line = FONT * PT_MM * 1.25
    head_h = line * max(h.count("\n") + 1 for h in header) * 0.85
    y = top
    for x, a, h in zip(col_x, align, header):
        ax.text(x, y + head_h, h, ha=a, va="bottom", fontsize=FONT - 3, color=HEAD, linespacing=1.1)
    y += head_h + 1.8
    ax.plot([0, w_mm], [y, y], color=RULE, lw=1.2)
    row_h = line * 1.25
    for r, row in enumerate(rows):
        last = bold_last and r == len(rows) - 1
        if last:
            ax.plot([0, w_mm], [y, y], color=RULE, lw=1.2)
        yc = y + row_h / 2
        if swatches and swatches[r]:
            ax.add_patch(Rectangle((0, yc - 2.2), 4.4, 4.4, fc=swatches[r], ec="none"))
        for x, a, v in zip(col_x, align, row):
            ax.text(x, yc, v, ha=a, va="center", fontsize=FONT, fontweight="bold" if last else "normal")
        y += row_h
    ax.plot([0, w_mm], [y, y], color=RULE, lw=1.2)
    return y


AOIS = [("aoi02", "Palamas"), ("aoi03", "Larissa"), ("aoi04", "Stefanovikio"), ("aoi05", "Karditsa")]


def scores(tp, fp, fn):
    return tp / (tp + fp + fn), tp / (tp + fp), tp / (tp + fn)


def validation_table(w_mm=125, h_mm=120):
    rows, tot = [], np.zeros(3)
    for code, name in AOIS:
        with rasterio.open(PROJECT / "05_validation" / f"{code}_classes_20230912.tif") as r:
            a = r.read(1)
        c = np.array([(a == 1).sum(), (a == 2).sum(), (a == 3).sum()], dtype=float)
        tot += c
        rows.append([name + ("†" if code == "aoi04" else "")] + [f"{v:.2f}" for v in scores(*c)])
    rows.append(["All four areas"] + [f"{v:.2f}" for v in scores(*tot)])
    fig, ax = canvas(w_mm, h_mm)
    end = draw_table(ax, w_mm, ["EMS area", "IoU", "Precision", "Recall"], rows,
                     col_x=[0, 68, 98, w_mm], align=["left", "right", "right", "right"])
    h_mm = fit_height(fig, ax, w_mm, end)
    out = HERE / "table_validation.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out, f"{w_mm} x {h_mm:.0f} mm", rows


def exposure_table(w_mm=125, h_mm=120):
    t = pyogrio.read_dataframe(PROJECT / "08_exposure" / "exposure_20230907.gpkg")
    obs = [int(t[(t.band == b) & (t.source == "observed")]["count"].sum()) for b in BANDS]
    inf = [int(t[(t.band == b) & (t.source == "inferred")]["count"].sum()) for b in BANDS]
    rows = [[b, f"{o:,}", f"{i:,}", f"{o + i:,}"] for b, o, i in zip(BANDS, obs, inf)]
    rows.append(["All", f"{sum(obs):,}", f"{sum(inf):,}", f"{sum(obs) + sum(inf):,}"])
    fig, ax = canvas(w_mm, h_mm)
    end = draw_table(ax, w_mm, ["Water depth", "Radar-\ndetected", "Inferred", "Total"], rows,
                     col_x=[7, 66, 96, w_mm], align=["left", "right", "right", "right"],
                     swatches=BAND_COLOURS + [None])
    h_mm = fit_height(fig, ax, w_mm, end)
    out = HERE / "table_exposure.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out, f"{w_mm} x {h_mm:.0f} mm", rows


def km2(path):
    with rasterio.open(path) as r:
        return (r.read(1) == 1).sum() * 400 / 1e6


def key_numbers(w_mm=440, h_mm=46):
    peak = km2(PROJECT / "09_timeseries" / "f0907.tif")
    maxx = km2(PROJECT / "09_timeseries" / "max_extent.tif")
    t = pyogrio.read_dataframe(PROJECT / "08_exposure" / "exposure_20230907.gpkg")
    bld = int(t["count"].sum())
    tp = fp = fn = 0
    for code, _ in AOIS:
        with rasterio.open(PROJECT / "05_validation" / f"{code}_classes_20230912.tif") as r:
            a = r.read(1)
        tp += (a == 1).sum(); fp += (a == 2).sum(); fn += (a == 3).sum()
    iou = tp / (tp + fp + fn)
    tiles = [(f"{peak:,.0f} km²", "flooded on 7 Sep 2023,\nthe largest extent in one image"),
             (f"{maxx:,.0f} km²", "maximum extent: flooded on 7 Sep\nor on 2+ dates (6–19 Sep)"),
             (f"{bld:,}", "buildings in the mapped flood,\n7 Sep 2023 (9 in 10 inferred)"),
             (f"{iou:.2f} IoU", "agreement with Copernicus\nEMS flood maps (12 Sep)")]
    fig, ax = canvas(w_mm, h_mm)
    gap = 8
    tw = (w_mm - gap * (len(tiles) - 1)) / len(tiles)
    for k, (num, lab) in enumerate(tiles):
        x = k * (tw + gap)
        ax.add_patch(Rectangle((x, 0), tw, 1.6, fc=S1_BLUE, ec="none"))
        ax.text(x, 5, num, ha="left", va="top", fontsize=44, fontweight="bold")
        ax.text(x, 27, lab, ha="left", va="top", fontsize=FONT - 2, color="#d0d0d0", linespacing=1.2)
    out = HERE / "key_numbers.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out, [t[0] for t in tiles]


# Map colours, read from the QGIS project (depth_m_20230907, buildings_flooded, max_extent).
DEPTH_COLOURS = ["#d0e8ff", "#91c6e7", "#3f8fc5", "#08306b"]
MAX_EXTENT = "#a993c6"


def map_legend(font=8, w_mm=74, light=False):
    """Compact legend for the maps, at body-text size: shared depth bands for water and buildings.
    light=True: white box with dark text, for placing on top of a map."""
    bg, fg, hd, edge = ("white", "#1a1a1a", "#555555", "#8a8a8a") if light else ("black", "white", HEAD, "none")
    lh = font * PT_MM * 1.55          # row height
    pad = 2.5
    lab_w = 17                        # width of the row-label column
    col_w = (w_mm - 2 * pad - lab_w) / 4
    h_mm = pad * 2 + lh * 5.2
    fig, ax = canvas(w_mm, h_mm)
    ax.add_patch(Rectangle((0.2, 0.2), w_mm - 0.4, h_mm - 0.4, fc=bg, ec="#8a8a8a" if light else RULE, lw=0.8))
    y = pad + lh * 0.5
    ax.text(pad, y, "Estimated water depth, 7 Sep 2023", va="center", fontsize=font, fontweight="bold", color=fg)
    y += lh
    cx = [pad + lab_w + col_w * (k + 0.5) for k in range(4)]
    for x, b in zip(cx, ["< 0.6", "0.6–1.5", "1.5–2.4", "> 2.4 m"]):
        ax.text(x, y, b, ha="center", va="center", fontsize=font - 1, color=hd)
    s = font * PT_MM * 0.95           # swatch size
    y += lh
    ax.text(pad, y, "Water", va="center", fontsize=font, color=fg)
    for x, c in zip(cx, DEPTH_COLOURS):
        ax.add_patch(Rectangle((x - s, y - s / 2), 2 * s, s, fc=c, ec=edge, lw=0.5))
    y += lh
    ax.text(pad, y, "Buildings", va="center", fontsize=font, color=fg)
    for x, c in zip(cx, BAND_COLOURS):
        ax.plot(x, y, "o", ms=font * 0.75, mfc=c, mec="#333333", mew=0.5)
    y += lh * 1.1
    ax.add_patch(Rectangle((pad, y - s / 2), 2 * s, s, fc=MAX_EXTENT, ec=edge, lw=0.5))
    ax.text(pad + 2 * s + 1.5, y, "Flooded on 2+ other dates, 6–19 Sep (maximum extent)",
            va="center", fontsize=font - 1, color=fg)
    out = HERE / ("legend_maps_white.png" if light else "legend_maps.png")
    fig.savefig(out, dpi=600, facecolor=bg)
    plt.close(fig)
    return out, f"{w_mm} x {h_mm:.1f} mm"


if __name__ == "__main__":
    for f in (validation_table, exposure_table, key_numbers, map_legend):
        print(f())
    print(map_legend(light=True))
