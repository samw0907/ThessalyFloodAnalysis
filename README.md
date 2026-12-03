# Storm Daniel floods, Thessaly (Greece), September 2023: flood extent, depth and building exposure from Sentinel-1

Storm Daniel brought record rainfall to central Greece on 4–7 September 2023 and flooded large parts of the Thessaly plain. This project maps the floods with free Sentinel-1 radar imagery and Copernicus data. It produces:

- **flood extent** on five dates (6–19 Sep), plus a maximum extent;
- **flood depth** at the peak, estimated from the terrain;
- **flooded buildings by depth band**;
- **validation** against independent Copernicus Emergency Management Service (EMS) maps.

It also compares several standard flood-mapping methods side by side.

The whole workflow is scripted in Python and can be repeated by hand in QGIS.

![Estimated flood depth and flooded buildings, 7 September 2023](outputs/figures/fig01_depth_buildings_20230907.png)

## Key results

| | |
|---|---|
| **Peak flood extent observed by radar** (7 Sep 16:24 UTC) | **653 km²** |
| Additional water inferred in built-up areas | 77 km² |
| Median estimated depth (radar-observed flood, 7 Sep) | 0.58 m (90th percentile 1.77 m) |
| **Flooded buildings, 7 Sep** | **22,273** |
| – depth < 0.6 m / 0.6–1.5 m / 1.5–2.4 m / > 2.4 m | 14,652 / 6,442 / 1,016 / 163 |
| – where radar observed floodwater / inferred in built-up areas | 2,516 / 19,757 |
| **Validation, 12 Sep** (four EMS areas, independent optical reference taken the same day) | **IoU 0.568, precision 0.85, recall 0.63** |

**IoU** (intersection over union) is the overlap between our flood map and the reference, divided by their combined area. 1 means a perfect match.

These figures are estimates. Validation, depth accuracy and building counts each have limits, set out in [Limitations](#limitations).

## How it works

1. **Images.** For each flood date we use a Sentinel-1 radar image and a "before" image from the same orbit track, 12 days earlier. A track is a fixed orbit path, so the same track means the same viewing geometry, and any change comes from the ground, not the angle. Both images are calibrated and terrain-corrected in ESA SNAP, giving γ⁰ backscatter (the radar return) at 20 m resolution. Then both are resampled onto one common grid.
2. **Flood extent.** Calm water reflects the radar signal away from the satellite, so flooded fields turn dark. We flag pixels that became clearly darker using the UN-SPIDER Recommended Practice rule: after ÷ before (in dB) above 1.25. We then remove:
   - permanent water;
   - slopes steeper than 5°;
   - patches smaller than 0.5 ha;
   - dense settlements, where radar detections are unreliable.
3. **Depth.** At the edge of a flood the water meets the ground, so ground height along the edge gives the water level. FLEXTH (EC Joint Research Centre) estimates this from many edge points on the FABDEM terrain model; depth = water level − ground. FLEXTH also spreads water into built-up areas where the terrain allows, because radar cannot see water between buildings.
4. **Buildings.** Each Microsoft building footprint is sampled at its centre and classed into depth bands of < 0.6, 0.6–1.5, 1.5–2.4 and > 2.4 m (roughly 2, 5 and 8 ft). Buildings in observed and inferred water are kept separate.
5. **Validation.** We compare against Copernicus EMS flood maps drawn from optical satellite images taken the same day. Scoring happens only where EMS actually mapped (cloud-free, inside its area of interest).

Full details, with every decision and the reasons for it, are in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Results in figures

### Flood extent over time

![Flood extent over time](outputs/figures/fig02_extent_timeseries.png)

The flood peaked around 7 September at about 650 km² of radar-visible water. By 12 September it had receded to about 290 km², and by 18–19 September to about 250 km².

Each date comes from a different orbit track, so the imaged area differs slightly. The **maximum extent** is **751 km²**, counting land flooded on the peak date (7 Sep) or on at least two dates. Counting land flooded on any single date gives 974 km², but that includes false alarms from the weaker dates, so treat it as an upper bound.

### What the radar sees

![Before, after and change around Palamas](outputs/figures/fig03_backscatter_change_palamas.png)

### Validation against Copernicus EMS

![Agreement map, Palamas, 12 September](outputs/figures/fig04_validation_palamas_20230912.png)

| Date | Reference | IoU | Precision | Recall |
|---|---|---|---|---|
| **12 Sep** | 4 EMS areas, SPOT optical, same day | **0.568** | 0.852 | 0.630 |
| **19 Sep** | 3 EMS areas, WorldView-2, same day | 0.422 | 0.496 | 0.739 |
| **18 Sep** | 1 EMS area, WorldView-2, same day | 0.195 | 0.270 | 0.411 |
| 7 Sep | EMS map made from the same Sentinel-1 image | 0.720 | 0.756 | 0.938 |
| 6 Sep | EMS map made from the same Sentinel-1 image | 0.430 | 0.600 | 0.602 |

Only the 12, 18 and 19 Sep comparisons are **independent**. EMS produced its 6 and 7 Sep maps from the same Sentinel-1 images we use, so those rows show how well two methods agree, not how accurate either is.

When the radar map says "flooded", it is usually right. Its misses are mostly patchy fields where the radar shows no darkening at all: likely flooded crops (stems plus water brighten the signal) or wet ground that the optical analysts mapped as flood. In three of the four 12 Sep areas, 58–65 % of the false alarms fall on ground EMS labels "flood trace", meaning recently drained.

### Comparing flood-mapping methods

![Method comparison](outputs/figures/fig05_method_comparison.png)

There is no single standard method for SAR flood mapping. So we ran several established "blind" methods (no reference data used) on the same images and scored them the same way. We also included Copernicus Global Flood Monitoring (GFM), an automated operational service, and a "calibrated" best case where the threshold was tuned to the EMS maps.

- **A single image is not enough.** Thresholding only the flood-day image works at the peak, when water fills much of the image. On other dates it splits dry land into two classes and flags much of it as water.
- **Before/after change detection is robust.** The simple UN-SPIDER rule scores as well as the tuned threshold on 12 Sep.
- **No method wins everywhere.** Every method struggles on 18 Sep, when the radar signal was weak.

### Towns: a known weak spot, handled explicitly

![Settlement mask, Larissa](outputs/figures/fig06_settlement_mask_larissa.png)

### Depth and flooded buildings

![Depth methods compared](outputs/figures/fig07_depth_methods_palamas.png)

![Buildings by depth band](outputs/figures/fig08_buildings_by_depth_band.png)

### Image timing

![Acquisition timeline](outputs/figures/fig09_acquisition_timeline.png)

## Limitations

- **Radar cannot see water in towns or under crops.**
  - **Towns:** radar detections in dense settlements are masked out. Flooding there is inferred from the terrain and reported separately. Most flooded buildings (19,757 of 22,273 on 7 Sep) are in this inferred category.
  - **Crops:** water under standing crops brightens the signal rather than darkening it, and is largely missed.
- **Depths are indicative.** They come from a 30 m terrain model with about 1–2 m vertical error. In villages they are underestimated: Metamorfosi was reported under 4–5 m of water, while this method gives about 0.4 m (median) and 2.5 m (maximum) there. EMS's own depth product shows the same pattern. Treat depth as bands, not exact values.
- **Timing.** Sentinel-1 images the area every few days, and floods change within hours. The closest image to the peak was 7 Sep 16:24 UTC, possibly after the highest water in places.
- **Validation is limited by the reference maps.**
  - Optical references have their own errors.
  - Clouds left 28–34 % of the Karditsa area unmapped on 12 and 18 Sep.
  - On 12 Sep the Stefanovikio area was only partly imaged by Sentinel-1.
- **20 m resolution** blurs narrow channels, streets and individual plots. Commercial high-resolution, high-revisit SAR constellations address exactly these limits.

## Repository layout

```
config/pipeline_config.yaml   study area, image pairs, references, parameters
src/pipeline/                 download, process (SNAP), grid, change, methods, validate,
                              terrain, depth, flexth, exposure
scripts/                      runnable steps (see below)
tests/unit/                   unit tests (pytest)
outputs/figures/              figures shown above
docs/METHODOLOGY.md           full methodology
```

## How to run

Requirements:
- Python 3.11+ with `requirements.txt` installed;
- ESA SNAP 9 or later (with `gpt` on the system);
- a free Copernicus Data Space account. Credentials go in `config/.env` as `CDSE_USER` and `CDSE_PASSWORD`; this file is never committed.

```bash
python scripts/download_external.py     # FABDEM, building footprints, FLEXTH script, Natural Earth
python scripts/check_scenes.py          # check Sentinel-1 coverage of every pass
python scripts/run_processing.py        # download and geocode all passes (hours; SNAP)
python scripts/fetch_ems.py             # Copernicus EMS EMSR692 reference products
python scripts/download_jrc.py          # JRC Global Surface Water occurrence
python scripts/prepare_terrain.py       # slope mask on the analysis grid
python scripts/run_analysis.py          # change detection + validation per pair
python scripts/run_methods.py           # all methods, incl. GFM download -> method_comparison.csv
python scripts/run_flexth.py 20230907 20230912 --method unspider_vv_settle --builtup-buffer-m 40
python scripts/run_exposure.py 20230907 20230912
python scripts/run_flexth.py 20230907 20230912   # depth on the as-published map, for comparison
python scripts/compare_depth.py
python scripts/run_extent_summary.py
python scripts/make_figures.py
```

`download_external.py` puts each dataset in its own folder under `data/external/`. The FLEXTH script is downloaded unmodified, and `run_flexth.py` points it at the project's input and output folders.

Tests and lint: `pytest tests/unit` and `flake8 src scripts tests`. CI runs both, plus a Docker smoke test.

## Data and credits

- Contains modified Copernicus Sentinel data (2023), processed with ESA SNAP via pyroSAR.
- Copernicus Emergency Management Service © European Union: Rapid Mapping activation EMSR692; Global Flood Monitoring (GFM).
- FABDEM v1-2 (Hawker et al. 2022), University of Bristol, CC BY-NC-SA 4.0.
- Microsoft Global ML Building Footprints, ODbL.
- JRC Global Surface Water (Pekel et al. 2016).
- FLEXTH: Betterle, A. & Salamon, P. (2024), *Water depth estimate and flood extent enhancement for satellite-based inundation maps*, NHESS 24, 2817–2836. Code: EC JRC, EUPL 1.2.
- UN-SPIDER Recommended Practice: Flood mapping and damage assessment using Sentinel-1 SAR data in Google Earth Engine.
- Natural Earth (public domain).
