# scripts/make_figures.py
# Annotated figures for the README, written to outputs/figures/.
# Requires the analysis outputs (run_analysis, run_methods, run_flexth with
# --method unspider_vv_settle --builtup-buffer-m 40, run_exposure,
# run_extent_summary).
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

PLACES = {"Larissa": (39.6383, 22.4161), "Karditsa": (39.3650, 21.9236), "Trikala": (39.5561, 21.7679),
          "Farsala": (39.2950, 22.3848), "Palamas": (39.4674, 22.0826), "Metamorfosi": (39.5072, 22.0539),
          "Vlochos": (39.5210, 22.0910), "Farkadona": (39.5923, 22.0689)}

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "DejaVu Sans"],
                     "font.size": 10, "axes.edgecolor": BASE, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.titlecolor": INK, "axes.titlesize": 11, "axes.titleweight": "bold"})

CFG = load_config()
PROF = analysis_grid(CFG)
T = PROF["transform"]
H, W = PROF["height"], PROF["width"]
X0, Y1 = T.c, T.f
X1, Y0 = X0 + W * T.a, Y1 + H * T.e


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


def km_axes(ax, label=True):
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color(BASE)
        s.set_linewidth(0.6)


def scalebar(ax, km, loc=(0.05, 0.05)):
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    x = x0 + loc[0] * (x1 - x0)
    y = y0 + loc[1] * (y1 - y0)
    halo = [pe.withStroke(linewidth=3.5, foreground="white")]
    ax.plot([x, x + km], [y, y], color=INK, lw=2, solid_capstyle="butt", path_effects=halo, zorder=9)
    ax.text(x + km / 2, y + 0.015 * (y1 - y0), f"{km:g} km", ha="center", va="bottom", fontsize=8, color=INK,
            path_effects=halo, zorder=9)


def north(ax, loc=(0.95, 0.88)):
    ax.annotate("N", xy=(loc[0], loc[1] + 0.07), xytext=(loc[0], loc[1]), xycoords="axes fraction",
                ha="center", va="center", fontsize=9, fontweight="bold", color=INK,
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.2))


def label_places(ax, names, fs=8.5):
    xmin, xmax = sorted(ax.get_xlim())
    ymin, ymax = sorted(ax.get_ylim())
    for n in names:
        x, y = utm(*PLACES[n])
        x, y = x / 1000, y / 1000
        if xmin < x < xmax and ymin < y < ymax:
            ax.plot(x, y, "o", ms=3.5, mfc="white", mec=INK, mew=0.8, zorder=6)
            ax.text(x + 0.4, y + 0.4, n, fontsize=fs, color=INK, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.75))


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
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path)


def flood_map(pair_name, method=MAIN):
    return read(os.path.join(pair_dir(CFG, get_pair(CFG, pair_name)), "methods", method, "flood.tif")).astype(bool)


# --- figures -------------------------------------------------------------------

def fig01():
    """Hero map: 7 Sep depth with flooded buildings by depth band, plus zoom and locator."""
    base = os.path.join(pair_dir(CFG, get_pair(CFG, "20230907")), "depth", DEPTH_RUN)
    depth = read(os.path.join(base, "depth_m.tif"))
    b = gpd.read_file(os.path.join(base, "buildings.gpkg")).to_crs(PROF["crs"])
    c = b.geometry.centroid
    b["x"], b["y"] = c.x / 1000, c.y / 1000
    with open(os.path.join(base, "exposure.json"), encoding="utf-8") as f:
        expo = json.load(f)

    fig = plt.figure(figsize=(15, 9.2))
    ax = fig.add_axes([0.0, 0.0, 0.62, 0.92])
    axz = fig.add_axes([0.64, 0.30, 0.36, 0.62])
    axl = fig.add_axes([0.64, 0.02, 0.17, 0.24])

    def draw(a, rs, cs, ms):
        background(a, rs, cs)
        a.imshow(np.ma.masked_invalid(depth[rs, cs]), cmap=DEPTH_CMAP, vmin=0, vmax=3, extent=extent_of(rs, cs),
                 interpolation="nearest", zorder=1)
        e = extent_of(rs, cs)
        sub = b[(b.x > e[0]) & (b.x < e[1]) & (b.y > e[2]) & (b.y < e[3])]
        for i, lab in enumerate(BAND_LABELS):
            s = sub[sub.band == lab]
            a.scatter(s.x, s.y, s=ms * (1 + 0.5 * i), c=BAND_COLOURS[i], lw=0, zorder=3 + i)
        a.set_xlim(e[0], e[1])
        a.set_ylim(e[2], e[3])
        km_axes(a)

    draw(ax, *FULL, ms=1.5)
    label_places(ax, ["Larissa", "Karditsa", "Trikala", "Farsala", "Palamas", "Farkadona"])
    scalebar(ax, 20)
    north(ax)
    ax.set_title("Storm Daniel, Thessaly: estimated flood depth and flooded buildings, 7 Sep 2023 16:24 UTC",
                 loc="left")
    zx, zy = utm(39.495, 22.07)
    zr = window(zx, zy, 5)
    ze = extent_of(*zr)
    ax.add_patch(Rectangle((ze[0], ze[2]), ze[1] - ze[0], ze[3] - ze[2], fill=False, ec=INK, lw=1.2, zorder=8))
    draw(axz, *zr, ms=4)
    label_places(axz, ["Palamas", "Metamorfosi", "Vlochos"], fs=9)
    scalebar(axz, 2)
    axz.set_title("Zoom: Palamas, Metamorfosi, Vlochos", loc="left")

    # locator
    with zipfile.ZipFile("data/external/naturalearth/ne_110m_admin_0_countries.zip") as z:
        shp = [n for n in z.namelist() if n.endswith(".shp")][0]
    world = gpd.read_file(f"zip://data/external/naturalearth/ne_110m_admin_0_countries.zip!{shp}")
    world.plot(ax=axl, color="#e4e4e4", edgecolor="white", lw=0.5)
    world[world["ADMIN"] == "Greece"].plot(ax=axl, color="#c9c9c9", edgecolor="white", lw=0.5)
    bb = CFG["study_area"]["processing_bbox"]
    axl.add_patch(Rectangle((bb[0], bb[1]), bb[2] - bb[0], bb[3] - bb[1], fc="none", ec=ORANGE, lw=1.8))
    axl.set_xlim(19, 29)
    axl.set_ylim(34.5, 42)
    axl.set_xticks([])
    axl.set_yticks([])
    axl.set_title("Study area, Greece", loc="left", fontsize=9)

    # legend + key numbers
    tot = expo["by_band"]["total"]
    handles = [Line2D([], [], marker="o", ls="", mfc=BAND_COLOURS[i], mec="none", ms=6 + i,
                      label=f"{lab}: {tot[lab]:,} buildings") for i, lab in enumerate(BAND_LABELS)]
    leg = fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.825, 0.13), frameon=False,
                     title="Flooded buildings by depth", title_fontsize=9, fontsize=8.5, alignment="left")
    leg.get_title().set_color(INK)
    cax = fig.add_axes([0.835, 0.06, 0.15, 0.018])
    sm = plt.cm.ScalarMappable(cmap=DEPTH_CMAP, norm=plt.Normalize(0, 3))
    cb = fig.colorbar(sm, cax=cax, orientation="horizontal", extend="max")
    cb.set_label("Water depth (m)", color=INK2, fontsize=8.5)
    cb.outline.set_visible(False)
    obs = sum(expo["by_band"]["observed"][k] for k in BAND_LABELS)
    inf = sum(expo["by_band"]["inferred"][k] for k in BAND_LABELS)
    fig.text(0.0, -0.03, f"{expo['flooded_buildings']:,} flooded buildings: {obs:,} where Sentinel-1 observed "
             f"floodwater, {inf:,} in built-up areas where water was inferred from terrain (radar cannot see "
             "floodwater between buildings).\nDepth: FLEXTH (Betterle & Salamon 2024) on FABDEM; indicative, "
             "typically underestimates in villages. Flood extent: Sentinel-1 VV change detection, UN-SPIDER rule.",
             fontsize=8.5, color=INK2, va="top")
    save(fig, "fig01_depth_buildings_20230907.png")


def fig02():
    """Flood extent time series: small multiples plus area chart."""
    with open(os.path.join(CFG["paths"]["analysis"], "summary", "extent_timeseries.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    fig = plt.figure(figsize=(15, 7))
    n = len(rows)
    for i, r in enumerate(rows):
        ax = fig.add_axes([i / n + 0.003, 0.40, 1 / n - 0.006, 0.50])
        pair = get_pair(CFG, r["pair"])
        observed = np.isfinite(read(os.path.join(pair_dir(CFG, pair), "metric.tif")))
        flood = flood_map(r["pair"])
        ax.imshow(np.where(observed, 1.0, np.nan), cmap=ListedColormap([LAND]), extent=extent_of(*FULL),
                  interpolation="nearest")
        ax.imshow(np.ma.masked_where(~flood, flood), cmap=ListedColormap([BLUE]), extent=extent_of(*FULL),
                  interpolation="nearest")
        km_axes(ax)
        t = datetime.fromisoformat(r["acquisition_utc"])
        ax.set_title(f"{t:%d %b %H:%M} UTC", loc="left", fontsize=10)
        ax.text(0.02, 0.02, f"{float(r['flooded_ha']):,.0f} ha\ntrack {r['track']} "
                f"{r['direction'].lower()[:4]}.", transform=ax.transAxes, fontsize=8.5, color=INK, va="bottom",
                bbox=dict(fc="white", ec="none", alpha=0.8, pad=1.5))
        if i == 0:
            label_places(ax, ["Larissa", "Karditsa", "Trikala"], fs=7.5)
    axb = fig.add_axes([0.05, 0.04, 0.6, 0.27])
    ts = [datetime.fromisoformat(r["acquisition_utc"]) for r in rows]
    ha = [float(r["flooded_ha"]) / 100 for r in rows]
    axb.plot(ts, ha, color=BLUE, lw=2, marker="o", ms=8, mec="white", mew=1.5, zorder=3)
    for t, v in zip(ts, ha):
        axb.text(t, v + 25, f"{v:,.0f} km²", ha="center", fontsize=8.5, color=INK)
    axb.set_ylabel("Flooded area (km²)")
    axb.set_ylim(0, 800)
    axb.grid(axis="y", color=GRID, lw=0.6)
    axb.spines[["top", "right"]].set_visible(False)
    axb.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    axb.axvspan(datetime(2023, 9, 4), datetime(2023, 9, 7, 23), color=GRID, alpha=0.6, lw=0)
    axb.text(datetime(2023, 9, 4, 6), 760, "Storm Daniel rainfall\n(4–7 Sep)", fontsize=8, color=INK2, va="top")
    axb.set_xlim(datetime(2023, 9, 3, 12), datetime(2023, 9, 20, 12))
    fig.text(0.68, 0.30, "How to read this", fontsize=10, fontweight="bold", color=INK)
    fig.text(0.68, 0.28, "Blue: floodwater detected by Sentinel-1 (UN-SPIDER change rule,\nsettlements and steep "
             "slopes masked). Grey: area imaged on that date.\nEach date comes from a different orbit track, so "
             "coverage differs.\n\nThe flood peaked around 7 Sep and receded over the next two\nweeks. 6 Sep was "
             "imaged mid-storm, when far less flooding was visible.\n18 and 19 Sep are similar in area "
             "but 18 Sep has a weak signal\n(lower validation score), so treat its map with caution.",
             fontsize=8.5, color=INK2, va="top")
    fig.suptitle("Flood extent over time, Thessaly plain, September 2023", x=0.005, y=0.97, ha="left", fontsize=13,
                 fontweight="bold", color=INK)
    save(fig, "fig02_extent_timeseries.png")


def fig03():
    """Before / after / change for Palamas, 7 Sep."""
    pair = get_pair(CFG, "20230907")
    bands = load_aligned_pair(CFG, pair, PROF)
    metric = read(os.path.join(pair_dir(CFG, pair), "metric.tif"))
    flood = flood_map("20230907")
    rs, cs = window(*utm(39.50, 22.07), 9)
    e = extent_of(rs, cs)
    fig, axs = plt.subplots(1, 3, figsize=(15, 5.6))
    for ax, arr, title in [(axs[0], bands["pre_VV"], "Before: 26 Aug 2023 (VV, dB)"),
                           (axs[1], bands["post_VV"], "After: 7 Sep 2023 (VV, dB)")]:
        im = ax.imshow(arr[rs, cs], cmap="Greys_r", vmin=-22, vmax=-2, extent=e, interpolation="nearest")
        ax.set_title(title, loc="left")
        km_axes(ax)
    cb = fig.colorbar(im, ax=axs[:2], orientation="horizontal", fraction=0.04, pad=0.03, shrink=0.5)
    cb.set_label("Backscatter (dB): dark = smooth surface such as calm water", color=INK2, fontsize=8.5)
    cb.outline.set_visible(False)
    im2 = axs[2].imshow(np.ma.masked_invalid(metric[rs, cs]), cmap=DEPTH_CMAP, vmin=0, vmax=15, extent=e,
                        interpolation="nearest")
    axs[2].contour(flood[rs, cs], levels=[0.5], colors=[ORANGE], linewidths=0.6, extent=e, origin="upper")
    axs[2].set_title("Change: backscatter decrease (dB)", loc="left")
    km_axes(axs[2])
    cb2 = fig.colorbar(im2, ax=axs[2], orientation="horizontal", fraction=0.04, pad=0.03, shrink=0.8)
    cb2.set_label("Decrease (dB); orange outline = mapped flood", color=INK2, fontsize=8.5)
    cb2.outline.set_visible(False)
    for ax in axs:
        label_places(ax, ["Palamas", "Metamorfosi", "Vlochos"], fs=8)
        scalebar(ax, 5)
    fig.suptitle("What the radar sees: flooded fields turn dark because calm water reflects the signal away "
                 "from the satellite", x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK)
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
    fig, ax = plt.subplots(figsize=(10, 8.5))
    background(ax, rs, cs)
    ax.imshow(cls[rs, cs], cmap=ListedColormap([(1, 1, 1, 0), BLUE, AQUA, ORANGE]), vmin=-0.5, vmax=3.5,
              extent=e, interpolation="nearest")
    km_axes(ax)
    label_places(ax, ["Palamas", "Metamorfosi", "Vlochos", "Farkadona"])
    scalebar(ax, 5)
    ax.legend(handles=[Patch(color=BLUE, label="Both: flooded in radar map and EMS"),
                       Patch(color=AQUA, label="Radar only (often recently drained ground)"),
                       Patch(color=ORANGE, label="EMS only: missed by radar")],
              loc="lower right", frameon=True, framealpha=0.9, edgecolor="none", fontsize=8.5)
    fig.suptitle("Validation, Palamas: Sentinel-1 (12 Sep 16:32 UTC) vs Copernicus EMS from SPOT optical "
                 "(12 Sep 08:54 UTC)", x=0.01, ha="left", fontsize=11, fontweight="bold", color=INK)
    fig.text(0.01, 0.06, f"IoU {m['iou']:.3f} · precision {m['precision']:.3f} · recall {m['recall']:.3f} "
             "(scored only where EMS mapped, cloud-free and imaged by Sentinel-1). Most misses are patchy fields "
             "\nwhere the radar shows no darkening: likely flooded crops (stems plus water brighten the signal) "
             "or wet ground mapped as flood from optical imagery.", fontsize=8.5, color=INK2, va="top")
    save(fig, "fig04_validation_palamas_20230912.png")


def fig05():
    """Method comparison: IoU by method for each date (dot plot)."""
    rows = list(csv.DictReader(open(os.path.join("data", "validation", "method_comparison.csv"), encoding="utf-8")))
    methods = [("unspider_vv_settle", "UN-SPIDER VV, settlements masked (main)"),
               ("unspider_vv", "UN-SPIDER VV, as published"), ("unspider_vh", "UN-SPIDER VH"),
               ("otsu_change", "Otsu threshold on change (VV+VH)"), ("otsu_post_vv", "Otsu on after image only (VV)"),
               ("otsu_post_vh", "Otsu on after image only (VH)"), ("gfm", "Copernicus GFM (automated service)"),
               ("calibrated", "Calibrated to EMS (best case, not blind)")]
    dates = [("20230912", "12 Sep\n(independent)"), ("20230919", "19 Sep\n(independent)"),
             ("20230918", "18 Sep\n(independent)"), ("20230907", "7 Sep\n(same image as EMS)"),
             ("20230906", "6 Sep\n(same image as EMS)")]
    iou = {(r["pair"], r["method"]): float(r["iou"]) for r in rows if r["reference"] == "pooled"}
    fig, axs = plt.subplots(1, len(dates), figsize=(15, 5), sharey=True)
    y = np.arange(len(methods))[::-1]
    for ax, (p, lab) in zip(axs, dates):
        for yi, (m, _) in zip(y, methods):
            v = iou[(p, m)]
            main = m == MAIN
            ax.plot([0, v], [yi, yi], color=GRID, lw=1, zorder=1)
            ax.plot(v, yi, "o", ms=9 if main else 7, color=BLUE if main else "#9c9c9c",
                    mec="white", mew=1, zorder=3, ls="none")
            ax.text(v + 0.03, yi, f"{v:.2f}", va="center", fontsize=8, color=INK if main else INK2)
        ax.set_xlim(0, 1)
        ax.set_title(lab, loc="left", fontsize=10)
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="y", length=0)
        ax.set_xlabel("IoU vs EMS")
    axs[0].set_yticks(y)
    axs[0].set_yticklabels([m[1] for m in methods])
    axs[0].get_yticklabels()[0].set_fontweight("bold")
    fig.subplots_adjust(top=0.80)
    fig.suptitle("Flood-mapping methods compared against Copernicus EMS maps (IoU: overlap ÷ union, 1 = perfect)",
                 x=0.01, y=0.99, ha="left", fontsize=12, fontweight="bold", color=INK)
    fig.text(0.01, -0.06, "Blind methods use no reference data. Single-image Otsu only works at the flood peak "
             "(7 Sep), when water fills enough of the image to give two histogram peaks; on other dates it "
             "splits dry land.\nAdding a pre-event image (change detection) fixes this. No method wins on every "
             "date; all struggle on 18 Sep, when the radar signal was weak.", fontsize=8.5, color=INK2, va="top")
    save(fig, "fig05_method_comparison.png")


def fig06():
    """Settlement mask: Larissa false positives before and after."""
    rs, cs = window(*utm(39.638, 22.416), 6)
    e = extent_of(rs, cs)
    settle = read(CFG["buildings"]["settlement_mask"]).astype(bool)
    fig, axs = plt.subplots(1, 2, figsize=(13, 6.2))
    for ax, method, title in [(axs[0], "unspider_vv", "UN-SPIDER as published"),
                              (axs[1], MAIN, "With settlements masked (main method)")]:
        f = flood_map("20230912", method)
        background(ax, rs, cs)
        ax.imshow(np.ma.masked_where(~settle[rs, cs], settle[rs, cs]), cmap=ListedColormap(["#ffffff"]),
                  alpha=0.75, extent=e, interpolation="nearest")
        ax.contour(settle[rs, cs].astype(float), levels=[0.5], colors=[INK2], linewidths=0.7, extent=e,
                   origin="upper")
        ax.imshow(np.ma.masked_where(~f[rs, cs], f[rs, cs]), cmap=ListedColormap([BLUE]), extent=e,
                  interpolation="nearest")
        n_ha = (f[rs, cs] & settle[rs, cs]).sum() * 0.04
        ax.set_title(f"{title}\n{n_ha:,.0f} ha 'flooded' inside settlements in this view", loc="left", fontsize=10)
        km_axes(ax)
        label_places(ax, ["Larissa"])
        scalebar(ax, 2)
    axs[1].legend(handles=[Patch(color=BLUE, label="Mapped flood, 12 Sep"),
                           Patch(fc="#ffffff", ec=INK2, label="Settlement mask (dense buildings)")],
                  loc="lower right", fontsize=8.5, framealpha=0.9, edgecolor="none")
    fig.suptitle("Towns cause false flood detections: Larissa, 12 Sep 2023", x=0.01, ha="left", fontsize=12,
                 fontweight="bold", color=INK)
    fig.text(0.01, 0.06, "Towns are bright to radar (walls and ground act as corner reflectors), with values near "
             "0 dB. The UN-SPIDER rule divides dB values, so a small change there\ngives a large ratio "
             "(−3.4 → −5.0 dB = 1.47 > 1.25). Radar detections in dense settlements are therefore not trusted; "
             "flooding in towns is inferred from terrain instead.", fontsize=8.5, color=INK2, va="top")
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
    fig, axs = plt.subplots(1, 3, figsize=(15, 5.8))
    panels = [(fwdet, f"FwDET (nearest edge)\nbias {cmp_['fwdet']['bias_m']:+.2f} m, r = {cmp_['fwdet']['r']:.2f}"),
              (flexth, f"FLEXTH (weighted edges)\nbias {cmp_['flexth']['bias_m']:+.2f} m, "
                       f"r = {cmp_['flexth']['r']:.2f}"),
              (ems, "Copernicus EMS depth\n(their extent, also FABDEM)")]
    for ax, (arr, title) in zip(axs, panels):
        background(ax, rs, cs)
        im = ax.imshow(np.ma.masked_invalid(arr[rs, cs]), cmap=DEPTH_CMAP, vmin=0, vmax=3, extent=e,
                       interpolation="nearest")
        ax.set_title(title, loc="left", fontsize=10)
        km_axes(ax)
        label_places(ax, ["Palamas", "Metamorfosi", "Vlochos"], fs=8)
        scalebar(ax, 5)
    cb = fig.colorbar(im, ax=axs, orientation="horizontal", fraction=0.04, pad=0.03, shrink=0.4, extend="max")
    cb.set_label("Water depth (m)", color=INK2)
    cb.outline.set_visible(False)
    fig.suptitle("Depth from terrain: why FLEXTH was chosen (Palamas, 12 Sep 2023; same radar flood map for "
                 "both methods)", x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK)
    fig.text(0.01, -0.02, "Both methods read the ground height at the flood edge as the water level. FwDET uses the "
             "single nearest edge pixel, so a patchy radar flood map gives levels that are too low.\nFLEXTH "
             "averages up to 200 edge pixels and closes small gaps first. Bias and correlation (r) are against "
             "EMS, which is itself a model, not measured depth.", fontsize=8.5, color=INK2, va="top")
    save(fig, "fig07_depth_methods_palamas.png")


def fig08():
    """Flooded buildings by depth band, observed vs inferred."""
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.8), sharey=True)
    for ax, p, title in [(axs[0], "20230907", "7 Sep 2023 (flood peak)"), (axs[1], "20230912", "12 Sep 2023")]:
        with open(os.path.join(pair_dir(CFG, get_pair(CFG, p)), "depth", DEPTH_RUN, "exposure.json"),
                  encoding="utf-8") as f:
            ex = json.load(f)["by_band"]
        x = np.arange(len(BAND_LABELS))
        o = np.array([ex["observed"][k] for k in BAND_LABELS])
        i = np.array([ex["inferred"][k] for k in BAND_LABELS])
        ax.bar(x, o, width=0.6, color=BLUE, label="Observed: radar saw floodwater at the building")
        ax.bar(x, i, width=0.6, bottom=o, color=ORANGE, label="Inferred: built-up area, water spread by terrain",
               edgecolor="white", linewidth=2)
        for xi, a, b_ in zip(x, o, i):
            ax.text(xi, a + b_ + max(o + i) * 0.02, f"{a + b_:,}", ha="center", fontsize=9, color=INK,
                    fontweight="bold")
            if a > max(o + i) * 0.10:
                ax.text(xi, a / 2, f"{a:,}", ha="center", va="center", fontsize=8, color="white")
            if b_ > max(o + i) * 0.10:
                ax.text(xi, a + b_ / 2, f"{b_:,}", ha="center", va="center", fontsize=8, color=INK)
        ax.set_xticks(x)
        ax.set_xticklabels(BAND_LABELS)
        ax.set_xlabel("Estimated water depth at building")
        ax.set_title(f"{title}: {int(o.sum() + i.sum()):,} buildings", loc="left")
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axs[0].set_ylabel("Buildings")
    axs[0].legend(loc="upper right", frameon=False, fontsize=8.5)
    fig.suptitle("Flooded buildings by depth band (bands ≈ 2 / 5 / 8 ft)", x=0.01, ha="left", fontsize=12,
                 fontweight="bold", color=INK)
    fig.text(0.01, -0.03, "Depth sampled at each building's centre (Microsoft Global ML Building Footprints). "
             "Most flooded buildings are 'inferred': radar cannot see water between buildings, so FLEXTH spreads "
             "water\ninto built-up areas wherever the ground lies below the nearby water level. Depths are "
             "indicative; in villages they are likely underestimated (e.g. Metamorfosi reported at 4–5 m).",
             fontsize=8.5, color=INK2, va="top")
    save(fig, "fig08_buildings_by_depth_band.png")


def fig09():
    """Acquisition timeline: Sentinel-1 passes and EMS reference images."""
    s1 = {}
    refs = []
    for p in CFG["pairs"]:
        s1[p["post"]] = (p["post_time"], p["track"], p["direction"], "post")
        s1.setdefault(p["pre"], (p["pre"] + "T12:00", p["track"], p["direction"], "pre"))
        for r in p["validation"]["references"]:
            refs.append((r["image_time"], r["label"], r.get("independent", True)))
    fig, ax = plt.subplots(figsize=(15, 4.2))
    ax.axvspan(datetime(2023, 9, 4), datetime(2023, 9, 7, 23), color=GRID, alpha=0.7, lw=0)
    ax.text(datetime(2023, 9, 4, 3), 2.45, "Storm Daniel rainfall (4–7 Sep)", fontsize=8.5, color=INK2)
    for d, (t, trk, direc, role) in s1.items():
        tt = datetime.fromisoformat(t)
        ax.plot(tt, 1.6, "o", ms=9, color=BLUE if role == "post" else "white", mec=BLUE, mew=1.5)
        ax.text(tt, 1.85, f"{tt:%d %b}\ntrk {trk}", ha="center", fontsize=7.5, color=INK)
    seen, last = set(), None
    for t, label, indep in sorted(refs):
        tt = datetime.fromisoformat(t)
        sensor = label.split("(")[1].split(",")[0] if "(" in label else ""
        if (tt.date(), sensor) in seen:
            continue
        seen.add((tt.date(), sensor))
        ax.plot(tt, 0.6, "s", ms=8, color=ORANGE if indep else "white", mec=ORANGE, mew=1.5)
        low = last is not None and (tt - last).total_seconds() < 1.5 * 86400
        ax.text(tt, -0.05 if low else 0.3, f"{tt:%d %b}\n{sensor}", ha="center", fontsize=7.5, color=INK,
                va="top")
        last = tt
    ax.set_yticks([1.6, 0.6])
    ax.set_yticklabels(["Sentinel-1 passes", "EMS reference images"])
    ax.set_ylim(-0.75, 2.7)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    ax.set_xlim(datetime(2023, 8, 23), datetime(2023, 9, 21))
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.legend(handles=[Line2D([], [], marker="o", ls="", color=BLUE, ms=8, label="Flood image"),
                       Line2D([], [], marker="o", ls="", mfc="white", mec=BLUE, ms=8, label="Before image"),
                       Line2D([], [], marker="s", ls="", color=ORANGE, ms=8, label="Independent optical reference"),
                       Line2D([], [], marker="s", ls="", mfc="white", mec=ORANGE, ms=8,
                              label="Made from the same Sentinel-1 image")],
              loc="upper left", ncol=4, frameon=False, fontsize=8.5, bbox_to_anchor=(0, -0.12))
    ax.set_title("Image timeline: each flood image is paired with a same-track before image and, where possible, "
                 "an optical reference taken the same day", loc="left", fontsize=11)
    save(fig, "fig09_acquisition_timeline.png")


FIGS = {"fig01": fig01, "fig02": fig02, "fig03": fig03, "fig04": fig04, "fig05": fig05, "fig06": fig06,
        "fig07": fig07, "fig08": fig08, "fig09": fig09}

if __name__ == "__main__":
    for name in sys.argv[1:] or FIGS:
        FIGS[name]()
