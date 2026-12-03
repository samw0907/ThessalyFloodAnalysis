# scripts/make_figures.py
# Figures for the README, written to outputs/figures/.
# Requires the analysis outputs (run_analysis, run_methods, run_flexth with
# --method unspider_vv_settle --builtup-buffer-m 40, run_flexth with the default
# method, compare_depth, run_exposure, run_extent_summary).
# Run from the project root: python scripts/make_figures.py [fig01 fig02 ...]
import csv
import json
import os
import sys
import zipfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.patheffects as pe  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, ListedColormap  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402
import geopandas as gpd  # noqa: E402
import rasterio  # noqa: E402
from rasterio.enums import Resampling  # noqa: E402
from rasterio.warp import transform as warp_xy  # noqa: E402

from src.utils.config import load_config, get_pair  # noqa: E402
from src.pipeline.change import load_aligned_pair, load_jrc_water_mask, pair_dir  # noqa: E402
from src.pipeline.depth import estimate_depth, load_dem  # noqa: E402
from src.pipeline.exposure import BAND_LABELS  # noqa: E402
from src.pipeline.grid import analysis_grid, warp_to_grid  # noqa: E402
from src.pipeline.validate import load_pair_references  # noqa: E402

OUT = os.path.join("outputs", "figures")
MAIN = "unspider_vv_settle"
DEPTH_RUN = "flexth_unspider_vv_settle_builtup40"

# palette (validated: categorical slots 1-3 all-pairs; orange ordinal ramp)
INK, INK2, GRID, BASE = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
BAND_COLOURS = ["#fd9243", "#f16913", "#c44103", "#8c2d04"]
DEPTH_CMAP = LinearSegmentedColormap.from_list(
    "depth", ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"])
LAND = "#f4f4f4"
CAPTION = dict(fontsize=11, color=INK2, va="top")
TITLE = dict(ha="left", fontsize=15, fontweight="bold", color=INK)

PLACES = {"Larissa": (39.6383, 22.4161), "Karditsa": (39.3650, 21.9236), "Trikala": (39.5561, 21.7679),
          "Farsala": (39.2950, 22.3848), "Palamas": (39.4674, 22.0826), "Metamorfosi": (39.5072, 22.0539),
          "Vlochos": (39.5210, 22.0910), "Farkadona": (39.5923, 22.0689)}

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "DejaVu Sans"],
                     "font.size": 12, "axes.edgecolor": BASE, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.titlecolor": INK, "axes.titlesize": 13, "axes.titleweight": "bold",
                     "legend.fontsize": 11})

CFG = load_config()
PROF = analysis_grid(CFG)
T = PROF["transform"]
H, W = PROF["height"], PROF["width"]
X0, Y1 = T.c, T.f


def read(path):
    with rasterio.open(path) as src:
        return src.read(1)


def utm(lat, lon):
    x, y = warp_xy("EPSG:4326", PROF["crs"], [lon], [lat])
    return x[0], y[0]


def window(cx, cy, half_km):
    """Row/col slices for a square window centred on (cx, cy) in UTM metres."""
    c0, r0 = ~T * (cx - half_km * 1000, cy + half_km * 1000)
    c1, r1 = ~T * (cx + half_km * 1000, cy - half_km * 1000)
    return slice(max(int(r0), 0), min(int(r1), H)), slice(max(int(c0), 0), min(int(c1), W))


def extent_of(rs, cs):
    """imshow extent in km for a row/col window."""
    return [(X0 + cs.start * T.a) / 1000, (X0 + cs.stop * T.a) / 1000,
            (Y1 + rs.stop * T.e) / 1000, (Y1 + rs.start * T.e) / 1000]


FULL = (slice(0, H), slice(0, W))


def plain_axes(ax):
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color(BASE)
        s.set_linewidth(0.6)


HALO = [pe.withStroke(linewidth=3.5, foreground="white")]


def scalebar(ax, km, loc=(0.05, 0.05)):
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    x = x0 + loc[0] * (x1 - x0)
    y = y0 + loc[1] * (y1 - y0)
    ax.plot([x, x + km], [y, y], color=INK, lw=2.5, solid_capstyle="butt", path_effects=HALO, zorder=9)
    ax.text(x + km / 2, y + 0.018 * (y1 - y0), f"{km:g} km", ha="center", va="bottom", fontsize=10, color=INK,
            path_effects=HALO, zorder=9)


def north(ax, loc=(0.95, 0.86)):
    ax.annotate("N", xy=(loc[0], loc[1] + 0.08), xytext=(loc[0], loc[1]), xycoords="axes fraction",
                ha="center", va="center", fontsize=11, fontweight="bold", color=INK,
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.4))


def label_places(ax, names, fs=10.5):
    xmin, xmax = sorted(ax.get_xlim())
    ymin, ymax = sorted(ax.get_ylim())
    for n in names:
        x, y = utm(*PLACES[n])
        x, y = x / 1000, y / 1000
        if xmin < x < xmax and ymin < y < ymax:
            ax.plot(x, y, "o", ms=4.5, mfc="white", mec=INK, mew=0.9, zorder=6)
            ax.text(x + 0.012 * (xmax - xmin), y + 0.012 * (ymax - ymin), n, fontsize=fs, color=INK, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))


_HILL = None


def hillshade():
    global _HILL
    if _HILL is None:
        dem = load_dem(CFG, PROF)
        dem = np.where(np.isfinite(dem), dem, np.nanmin(dem))
        dy, dx = np.gradient(dem, 20.0)
        slope = np.arctan(np.hypot(dx, dy))
        aspect = np.arctan2(-dx, dy)
        az, alt = np.radians(315), np.radians(45)
        hs = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
        _HILL = np.clip(hs, 0, 1)
    return _HILL


def background(ax, rs, cs):
    ax.imshow(hillshade()[rs, cs], cmap="Greys_r", vmin=-0.6, vmax=1.4, extent=extent_of(rs, cs),
              interpolation="bilinear", zorder=0)


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    fig.savefig(path, dpi=130, bbox_inches="tight", pad_inches=0.15, facecolor="white")
    plt.close(fig)
    print("wrote", path)


def flood_map(pair_name, method=MAIN):
    return read(os.path.join(pair_dir(CFG, get_pair(CFG, pair_name)), "methods", method, "flood.tif")).astype(bool)


# --- figures -------------------------------------------------------------------

def fig01():
    """Main map: 7 Sep depth with flooded buildings by depth band, plus zoom and locator."""
    base = os.path.join(pair_dir(CFG, get_pair(CFG, "20230907")), "depth", DEPTH_RUN)
    depth = read(os.path.join(base, "depth_m.tif"))
    b = gpd.read_file(os.path.join(base, "buildings.gpkg")).to_crs(PROF["crs"])
    c = b.geometry.centroid
    b["x"], b["y"] = c.x / 1000, c.y / 1000
    with open(os.path.join(base, "exposure.json"), encoding="utf-8") as f:
        expo = json.load(f)

    fig = plt.figure(figsize=(16, 9.6))
    ax = fig.add_axes([0.0, 0.0, 0.62, 0.92])
    axz = fig.add_axes([0.64, 0.33, 0.36, 0.59])
    axl = fig.add_axes([0.64, 0.02, 0.15, 0.25])

    def draw(a, rs, cs, ms):
        background(a, rs, cs)
        a.imshow(np.ma.masked_invalid(depth[rs, cs]), cmap=DEPTH_CMAP, vmin=0, vmax=3, extent=extent_of(rs, cs),
                 interpolation="nearest", zorder=1)
        e = extent_of(rs, cs)
        sub = b[(b.x > e[0]) & (b.x < e[1]) & (b.y > e[2]) & (b.y < e[3])]
        for i, lab in enumerate(BAND_LABELS):
            s = sub[sub.band == lab]
            inf, obs = s[s.source == "inferred"], s[s.source == "observed"]
            size = ms * (1 + 0.5 * i)
            a.scatter(inf.x, inf.y, s=size, facecolors="none", edgecolors=BAND_COLOURS[i], linewidths=0.6,
                      zorder=3 + i)
            a.scatter(obs.x, obs.y, s=size, c=BAND_COLOURS[i], lw=0, zorder=7 + i)
        a.set_xlim(e[0], e[1])
        a.set_ylim(e[2], e[3])
        plain_axes(a)

    draw(ax, *FULL, ms=2)
    label_places(ax, ["Larissa", "Karditsa", "Trikala", "Farsala", "Palamas", "Farkadona"])
    scalebar(ax, 20)
    north(ax)
    zx, zy = utm(39.495, 22.07)
    zr = window(zx, zy, 5)
    ze = extent_of(*zr)
    ax.add_patch(Rectangle((ze[0], ze[2]), ze[1] - ze[0], ze[3] - ze[2], fill=False, ec=INK, lw=1.4, zorder=12))
    draw(axz, *zr, ms=7)
    label_places(axz, ["Palamas", "Metamorfosi", "Vlochos"])
    scalebar(axz, 2)
    axz.set_title("Detail: Palamas, Metamorfosi, Vlochos", loc="left")

    with zipfile.ZipFile("data/external/naturalearth/ne_110m_admin_0_countries.zip") as z:
        shp = [n for n in z.namelist() if n.endswith(".shp")][0]
    world = gpd.read_file(f"zip://data/external/naturalearth/ne_110m_admin_0_countries.zip!{shp}")
    world.plot(ax=axl, color="#e4e4e4", edgecolor="white", lw=0.5)
    world[world["ADMIN"] == "Greece"].plot(ax=axl, color="#c9c9c9", edgecolor="white", lw=0.5)
    bb = CFG["study_area"]["processing_bbox"]
    axl.add_patch(Rectangle((bb[0], bb[1]), bb[2] - bb[0], bb[3] - bb[1], fc="none", ec=ORANGE, lw=2))
    axl.set_xlim(19, 29)
    axl.set_ylim(34.5, 42)
    axl.set_xticks([])
    axl.set_yticks([])
    axl.set_title("Location", loc="left", fontsize=11)

    tot = expo["by_band"]["total"]
    handles = [Line2D([], [], marker="o", ls="", mfc=BAND_COLOURS[i], mec="none", ms=7 + i,
                      label=f"{lab}: {tot[lab]:,}") for i, lab in enumerate(BAND_LABELS)]
    handles += [Line2D([], [], marker="o", ls="", mfc=INK2, mec="none", ms=7, label="observed by radar"),
                Line2D([], [], marker="o", ls="", mfc="none", mec=INK2, ms=7, label="inferred (built-up area)")]
    leg = fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.80, 0.10), frameon=False,
                     title="Flooded buildings by depth", title_fontsize=11.5, alignment="left")
    leg.get_title().set_color(INK)
    cax = fig.add_axes([0.81, 0.055, 0.17, 0.02])
    sm = plt.cm.ScalarMappable(cmap=DEPTH_CMAP, norm=plt.Normalize(0, 3))
    cb = fig.colorbar(sm, cax=cax, orientation="horizontal", extend="max")
    cb.set_label("Water depth (m)", color=INK2)
    cb.outline.set_visible(False)
    fig.text(0.0, 0.975, "Estimated flood depth and flooded buildings, Thessaly, 7 September 2023 16:24 UTC",
             **TITLE)
    fig.text(0.0, -0.015, f"{expo['flooded_buildings']:,} flooded buildings. Depth: FLEXTH on FABDEM (indicative). "
             "Extent: Sentinel-1 VV change detection (UN-SPIDER rule).", **CAPTION)
    save(fig, "fig01_depth_buildings_20230907.png")


def fig02():
    """Flood extent time series: small multiples plus area chart."""
    with open(os.path.join(CFG["paths"]["analysis"], "summary", "extent_timeseries.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    fig = plt.figure(figsize=(16, 7.4))
    aspect = H / W
    map_w = 1 / n - 0.008
    map_h = map_w * aspect * 16 / 7.4
    top = 0.90
    for i, r in enumerate(rows):
        ax = fig.add_axes([i / n + 0.004, top - map_h, map_w, map_h])
        pair = get_pair(CFG, r["pair"])
        observed = np.isfinite(read(os.path.join(pair_dir(CFG, pair), "metric.tif")))
        flood = flood_map(r["pair"])
        ax.imshow(np.where(observed, 1.0, np.nan), cmap=ListedColormap([LAND]), extent=extent_of(*FULL),
                  interpolation="nearest")
        ax.imshow(np.ma.masked_where(~flood, flood), cmap=ListedColormap([BLUE]), extent=extent_of(*FULL),
                  interpolation="nearest")
        plain_axes(ax)
        t = datetime.fromisoformat(r["acquisition_utc"])
        ax.set_title(f"{t:%d %b %H:%M} UTC", loc="left", fontsize=12)
        direction = "asc." if r["direction"].upper().startswith("ASC") else "desc."
        ax.text(0.03, 0.03, f"{float(r['flooded_ha']) / 100:,.0f} km²\ntrack {r['track']} {direction}",
                transform=ax.transAxes, fontsize=10.5, color=INK, va="bottom",
                bbox=dict(fc="white", ec="none", alpha=0.85, pad=2))
        if i == 0:
            label_places(ax, ["Larissa", "Karditsa", "Trikala"], fs=9)
    chart_top = top - map_h - 0.11
    axb = fig.add_axes([0.05, 0.06, 0.58, chart_top - 0.06])
    ts = [datetime.fromisoformat(r["acquisition_utc"]) for r in rows]
    km2 = [float(r["flooded_ha"]) / 100 for r in rows]
    axb.plot(ts, km2, color=BLUE, lw=2.5, marker="o", ms=9, mec="white", mew=1.5, zorder=3)
    for t, v in zip(ts, km2):
        axb.text(t, v + 35, f"{v:,.0f}", ha="center", fontsize=11, color=INK)
    axb.set_ylabel("Flooded area (km²)")
    axb.set_ylim(0, 800)
    axb.grid(axis="y", color=GRID, lw=0.6)
    axb.spines[["top", "right"]].set_visible(False)
    axb.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    axb.axvspan(datetime(2023, 9, 4), datetime(2023, 9, 7, 23), color=GRID, alpha=0.6, lw=0)
    axb.text(datetime(2023, 9, 4, 6), 770, "Storm Daniel rainfall\n(4–7 Sep)", fontsize=10, color=INK2, va="top")
    axb.set_xlim(datetime(2023, 9, 3, 12), datetime(2023, 9, 20, 12))
    fig.text(0.67, chart_top, "Blue: floodwater detected by Sentinel-1.\nGrey: area imaged on that date "
             "(each date is\na different orbit track, so coverage differs).\n\nThe 18 Sep map has a weak radar "
             "signal and\nthe lowest validation score.", **CAPTION)
    fig.text(0.004, 0.985, "Flood extent over time, Thessaly plain, September 2023", **TITLE)
    save(fig, "fig02_extent_timeseries.png")


def fig03():
    """Before / after / change for Palamas, 7 Sep."""
    pair = get_pair(CFG, "20230907")
    bands = load_aligned_pair(CFG, pair, PROF)
    metric = read(os.path.join(pair_dir(CFG, pair), "metric.tif"))
    flood = flood_map("20230907")
    rs, cs = window(*utm(39.50, 22.07), 9)
    e = extent_of(rs, cs)
    fig, axs = plt.subplots(1, 3, figsize=(16, 6.4), layout="compressed")
    for ax, arr, title in [(axs[0], bands["pre_VV"], "Before: 26 Aug 2023 (VV)"),
                           (axs[1], bands["post_VV"], "After: 7 Sep 2023 (VV)")]:
        im = ax.imshow(arr[rs, cs], cmap="Greys_r", vmin=-22, vmax=-2, extent=e, interpolation="nearest")
        ax.set_title(title, loc="left")
        plain_axes(ax)
    cb = fig.colorbar(im, ax=axs[:2], orientation="horizontal", fraction=0.05, shrink=0.5)
    cb.set_label("Backscatter (dB); dark = smooth surface such as calm water", color=INK2)
    cb.outline.set_visible(False)
    im2 = axs[2].imshow(np.ma.masked_invalid(metric[rs, cs]), cmap=DEPTH_CMAP, vmin=0, vmax=15, extent=e,
                        interpolation="nearest")
    axs[2].contour(flood[rs, cs], levels=[0.5], colors=[ORANGE], linewidths=0.7, extent=e, origin="upper")
    axs[2].set_title("Change: backscatter decrease", loc="left")
    plain_axes(axs[2])
    cb2 = fig.colorbar(im2, ax=axs[2], orientation="horizontal", fraction=0.05, shrink=0.9)
    cb2.set_label("Decrease (dB); orange outline = mapped flood", color=INK2)
    cb2.outline.set_visible(False)
    for ax in axs:
        label_places(ax, ["Palamas", "Metamorfosi", "Vlochos"])
        scalebar(ax, 5)
    fig.suptitle("Radar backscatter before and after the flood, Palamas area", x=0.0, y=1.03, **TITLE)
    save(fig, "fig03_backscatter_change_palamas.png")


def fig04():
    """Agreement map against EMS, Palamas, 12 Sep."""
    pair = get_pair(CFG, "20230912")
    valid = np.isfinite(read(os.path.join(pair_dir(CFG, pair), "metric.tif")))
    flood = flood_map("20230912")
    ref = [r for r in load_pair_references(CFG, pair, PROF, valid) if r["spec"]["name"] == "aoi02_monit01"][0]
    ev, em = ref["eval"], ref["raster"].astype(bool)
    cls = np.full(flood.shape, np.nan)
    cls[ev] = 0
    cls[ev & flood & em] = 1
    cls[ev & flood & ~em] = 2
    cls[ev & ~flood & em] = 3
    r, c = np.where(ev)
    rs, cs = slice(r.min(), r.min() + int((r.max() - r.min()) * 0.62)), slice(c.min(), c.max())
    e = extent_of(rs, cs)
    with open(os.path.join(pair_dir(CFG, pair), "methods", MAIN, "scores.json"), encoding="utf-8") as f:
        m = json.load(f)["per_reference"]["aoi02_monit01"]
    ratio = (rs.stop - rs.start) / (cs.stop - cs.start)
    fig, ax = plt.subplots(figsize=(9, 9 * ratio), layout="compressed")
    background(ax, rs, cs)
    ax.imshow(cls[rs, cs], cmap=ListedColormap([(1, 1, 1, 0), BLUE, AQUA, ORANGE]), vmin=-0.5, vmax=3.5,
              extent=e, interpolation="nearest")
    plain_axes(ax)
    label_places(ax, ["Palamas", "Metamorfosi", "Vlochos", "Farkadona"])
    scalebar(ax, 5)
    ax.legend(handles=[Patch(color=BLUE, label="Flooded in both"),
                       Patch(color=AQUA, label="Radar only"),
                       Patch(color=ORANGE, label="EMS only (missed by radar)")],
              loc="lower right", frameon=True, framealpha=0.92, edgecolor="none")
    ax.set_title(f"IoU {m['iou']:.3f} · precision {m['precision']:.3f} · recall {m['recall']:.3f}", loc="left",
                 fontsize=12, fontweight="normal", color=INK2)
    fig.suptitle("Sentinel-1 (12 Sep 16:32 UTC) vs Copernicus EMS from SPOT (12 Sep 08:54 UTC), Palamas", x=0.0,
                 **{**TITLE, "fontsize": 14})
    save(fig, "fig04_validation_palamas_20230912.png")


METHODS = [("unspider_vv_settle", "UN-SPIDER VV, settlements masked (main)"),
           ("unspider_vv", "UN-SPIDER VV, as published"), ("unspider_vh", "UN-SPIDER VH"),
           ("otsu_change", "Otsu on change (VV+VH)"), ("otsu_post_vv", "Otsu on post-event image (VV)"),
           ("otsu_post_vh", "Otsu on post-event image (VH)"), ("gfm", "Copernicus GFM"),
           ("calibrated", "Calibrated to EMS (upper bound)")]


def fig05():
    """Method comparison: IoU by method for each date (dot plot)."""
    with open(os.path.join("data", "validation", "method_comparison.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    dates = [("20230912", "12 Sep", "independent"), ("20230919", "19 Sep", "independent"),
             ("20230918", "18 Sep", "independent"), ("20230907", "7 Sep", "same image as EMS"),
             ("20230906", "6 Sep", "same image as EMS")]
    iou = {(r["pair"], r["method"]): float(r["iou"]) for r in rows if r["reference"] == "pooled"}
    fig, axs = plt.subplots(1, len(dates), figsize=(16, 6), sharey=True, layout="constrained")
    y = np.arange(len(METHODS))[::-1]
    for ax, (p, lab, kind) in zip(axs, dates):
        for yi, (m, _) in zip(y, METHODS):
            v = iou[(p, m)]
            main = m == MAIN
            ax.plot([0, v], [yi, yi], color=GRID, lw=1.2, zorder=1)
            ax.plot(v, yi, "o", ms=11 if main else 8, color=BLUE if main else "#9c9c9c",
                    mec="white", mew=1, zorder=3, ls="none")
            ax.text(v + 0.04, yi, f"{v:.2f}", va="center", fontsize=11, color=INK if main else INK2,
                    fontweight="bold" if main else "normal")
        ax.set_xlim(0, 1)
        ax.set_xticks([0, 0.5, 1])
        ax.set_title(f"{lab}\n", loc="left")
        ax.text(0, 1.01, kind, transform=ax.transAxes, fontsize=11, color=INK2, va="bottom")
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="y", length=0)
        ax.set_xlabel("IoU")
    axs[0].set_yticks(y)
    axs[0].set_yticklabels([m[1] for m in METHODS])
    axs[0].get_yticklabels()[0].set_fontweight("bold")
    axs[0].get_yticklabels()[0].set_color(INK)
    fig.suptitle("Flood-mapping methods scored against Copernicus EMS (pooled IoU; 1 = perfect agreement)", x=0.0,
                 **TITLE)
    save(fig, "fig05_method_comparison.png")


def fig06():
    """Settlement mask: Larissa false positives before and after."""
    rs, cs = window(*utm(39.638, 22.416), 6)
    e = extent_of(rs, cs)
    settle = read(CFG["buildings"]["settlement_mask"]).astype(bool)
    fig, axs = plt.subplots(1, 2, figsize=(14, 7.6), layout="compressed")
    for ax, method, title in [(axs[0], "unspider_vv", "UN-SPIDER rule as published"),
                              (axs[1], MAIN, "With dense settlements masked")]:
        f = flood_map("20230912", method)
        background(ax, rs, cs)
        ax.imshow(np.ma.masked_where(~settle[rs, cs], settle[rs, cs]), cmap=ListedColormap(["#ffffff"]),
                  alpha=0.75, extent=e, interpolation="nearest")
        ax.contour(settle[rs, cs].astype(float), levels=[0.5], colors=[INK2], linewidths=0.7, extent=e,
                   origin="upper")
        ax.imshow(np.ma.masked_where(~f[rs, cs], f[rs, cs]), cmap=ListedColormap([BLUE]), extent=e,
                  interpolation="nearest")
        n_ha = (f[rs, cs] & settle[rs, cs]).sum() * 0.04
        ax.set_title(f"{title}: {n_ha:,.0f} ha mapped as flood inside settlements", loc="left")
        plain_axes(ax)
        label_places(ax, ["Larissa"])
        scalebar(ax, 2)
    axs[1].legend(handles=[Patch(color=BLUE, label="Mapped flood, 12 Sep"),
                           Patch(fc="#ffffff", ec=INK2, label="Settlement mask")],
                  loc="lower right", framealpha=0.92, edgecolor="none")
    fig.suptitle("False flood detections in Larissa city, 12 September 2023", x=0.0, y=1.03, **TITLE)
    save(fig, "fig06_settlement_mask_larissa.png")


def fig07():
    """Depth method comparison: FwDET vs FLEXTH vs EMS, Palamas 12 Sep."""
    pair = get_pair(CFG, "20230912")
    base = pair_dir(CFG, pair)
    flood = flood_map("20230912", "unspider_vv")
    invalid = ~np.isfinite(read(os.path.join(base, "metric.tif")))
    pw = load_jrc_water_mask(CFG["paths"]["jrc_water"], PROF, 75).astype(bool)
    fwdet, _, _ = estimate_depth(load_dem(CFG, PROF), flood, permanent_water=pw & ~invalid, invalid=invalid,
                                 smooth_px=5)
    flexth = read(os.path.join(base, "depth", "flexth_unspider_vv", "depth_m.tif"))
    prod = "EMSR692_AOI02_DEL_MONIT01_v3"
    ems = warp_to_grid(f"data/external/ems/{prod}/{prod.replace('_v', '_waterDepthA_v')}.tif", PROF,
                       Resampling.average)
    with open(os.path.join("data", "analysis", "depth_comparison_flexth_fwdet_ems.json"), encoding="utf-8") as f:
        cmp_ = json.load(f)["20230912_AOI02"]
    rs, cs = window(*utm(39.53, 22.06), 9)
    e = extent_of(rs, cs)
    fig, axs = plt.subplots(1, 3, figsize=(16, 6.6), layout="compressed")
    panels = [(fwdet, f"FwDET: bias {cmp_['fwdet']['bias_m']:+.2f} m, r = {cmp_['fwdet']['r']:.2f}"),
              (flexth, f"FLEXTH: bias {cmp_['flexth']['bias_m']:+.2f} m, r = {cmp_['flexth']['r']:.2f}"),
              (ems, "Copernicus EMS water depth (model)")]
    for ax, (arr, title) in zip(axs, panels):
        background(ax, rs, cs)
        im = ax.imshow(np.ma.masked_invalid(arr[rs, cs]), cmap=DEPTH_CMAP, vmin=0, vmax=3, extent=e,
                       interpolation="nearest")
        ax.set_title(title, loc="left")
        plain_axes(ax)
        label_places(ax, ["Palamas", "Metamorfosi", "Vlochos"])
        scalebar(ax, 5)
    cb = fig.colorbar(im, ax=axs, orientation="horizontal", fraction=0.05, shrink=0.35, extend="max")
    cb.set_label("Water depth (m)", color=INK2)
    cb.outline.set_visible(False)
    fig.suptitle("Water depth from terrain: FwDET and FLEXTH compared with EMS, Palamas area, 12 September 2023",
                 x=0.0, y=1.03, **TITLE)
    save(fig, "fig07_depth_methods_palamas.png")


def fig08():
    """Flooded buildings by depth band, observed vs inferred."""
    data = {}
    for p in ("20230907", "20230912"):
        with open(os.path.join(pair_dir(CFG, get_pair(CFG, p)), "depth", DEPTH_RUN, "exposure.json"),
                  encoding="utf-8") as f:
            ex = json.load(f)["by_band"]
        data[p] = (np.array([ex["observed"][k] for k in BAND_LABELS]),
                   np.array([ex["inferred"][k] for k in BAND_LABELS]))
    ymax = max((o + i).max() for o, i in data.values()) * 1.08
    fig, axs = plt.subplots(1, 2, figsize=(15, 5.8), sharey=True, layout="constrained")
    for ax, p, title in [(axs[0], "20230907", "7 Sep 2023"), (axs[1], "20230912", "12 Sep 2023")]:
        o, i = data[p]
        x = np.arange(len(BAND_LABELS))
        ax.bar(x, o, width=0.62, color=BLUE, label="Observed by radar")
        ax.bar(x, i, width=0.62, bottom=o, color=ORANGE, label="Inferred (built-up area)",
               edgecolor="white", linewidth=2)
        for xi, a, b_ in zip(x, o, i):
            ax.text(xi, a + b_ + ymax * 0.015, f"{a + b_:,}", ha="center", fontsize=12, color=INK, fontweight="bold")
            if a > ymax * 0.05:
                ax.text(xi, a / 2, f"{a:,}", ha="center", va="center", fontsize=10.5, color="white")
            if b_ > ymax * 0.05:
                ax.text(xi, a + b_ / 2, f"{b_:,}", ha="center", va="center", fontsize=10.5, color=INK)
        ax.set_ylim(0, ymax)
        ax.set_xticks(x)
        ax.set_xticklabels(BAND_LABELS)
        ax.set_xlabel("Estimated water depth at building")
        ax.set_title(f"{title}: {int(o.sum() + i.sum()):,} flooded buildings", loc="left")
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axs[0].set_ylabel("Buildings")
    axs[0].legend(loc="upper right", frameon=False)
    fig.suptitle("Flooded buildings by depth band", x=0.0, **TITLE)
    save(fig, "fig08_buildings_by_depth_band.png")


def fig09():
    """Acquisition timeline: Sentinel-1 passes and EMS reference images."""
    s1 = {}
    refs = []
    for p in CFG["pairs"]:
        s1[p["post"]] = (p["post_time"], p["track"], "post")
        s1.setdefault(p["pre"], (p["pre"] + "T12:00", p["track"], "pre"))
        for r in p["validation"]["references"]:
            refs.append((r["image_time"], r["label"], r.get("independent", True)))
    fig, ax = plt.subplots(figsize=(16, 5), layout="constrained")
    ax.axvspan(datetime(2023, 9, 4), datetime(2023, 9, 7, 23), color=GRID, alpha=0.7, lw=0)
    ax.text(datetime(2023, 9, 4, 3), 2.75, "Storm Daniel rainfall (4–7 Sep)", fontsize=10.5, color=INK2)
    prev = None
    for t, trk, role in sorted(s1.values()):
        tt = datetime.fromisoformat(t)
        ax.plot(tt, 1.6, "o", ms=11, color=BLUE if role == "post" else "white", mec=BLUE, mew=1.8)
        high = prev is not None and (tt - prev).total_seconds() < 1.5 * 86400
        ax.text(tt, 2.2 if high else 1.85, f"{tt:%d %b}\ntrack {trk}", ha="center", fontsize=10, color=INK)
        prev = None if high else tt
    seen, last = set(), None
    for t, label, indep in sorted(refs):
        tt = datetime.fromisoformat(t)
        sensor = label.split("(")[1].split(",")[0] if "(" in label else ""
        if (tt.date(), sensor) in seen:
            continue
        seen.add((tt.date(), sensor))
        ax.plot(tt, 0.6, "s", ms=10, color=ORANGE if indep else "white", mec=ORANGE, mew=1.8)
        low = last is not None and (tt - last).total_seconds() < 1.5 * 86400
        ax.text(tt, -0.1 if low else 0.3, f"{tt:%d %b}\n{sensor}", ha="center", fontsize=10, color=INK, va="top")
        last = tt
    ax.set_yticks([1.6, 0.6])
    ax.set_yticklabels(["Sentinel-1", "EMS reference"])
    ax.set_ylim(-0.85, 3.0)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    ax.set_xlim(datetime(2023, 8, 23), datetime(2023, 9, 21))
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.legend(handles=[Line2D([], [], marker="o", ls="", color=BLUE, ms=9, label="Post-event image"),
                       Line2D([], [], marker="o", ls="", mfc="white", mec=BLUE, ms=9, label="Pre-event image"),
                       Line2D([], [], marker="s", ls="", color=ORANGE, ms=9, label="Independent optical reference"),
                       Line2D([], [], marker="s", ls="", mfc="white", mec=ORANGE, ms=9,
                              label="Reference derived from the same Sentinel-1 image")],
              loc="upper center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.1))
    fig.suptitle("Acquisition timeline: Sentinel-1 image pairs and Copernicus EMS reference images", x=0.0, **TITLE)
    save(fig, "fig09_acquisition_timeline.png")


FIGS = {"fig01": fig01, "fig02": fig02, "fig03": fig03, "fig04": fig04, "fig05": fig05, "fig06": fig06,
        "fig07": fig07, "fig08": fig08, "fig09": fig09}

if __name__ == "__main__":
    for name in sys.argv[1:] or FIGS:
        FIGS[name]()
