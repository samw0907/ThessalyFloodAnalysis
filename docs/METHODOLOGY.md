# Methodology

This document describes the full workflow behind the results in the [README](../README.md): the data, every processing step, each parameter and the reason for it, validation, and known limitations. All parameters live in [`config/pipeline_config.yaml`](../config/pipeline_config.yaml); the flood-mapping, depth and exposure parameters are in its `method` section.

1. [Study area and event](#1-study-area-and-event)
2. [Sentinel-1 image pairs](#2-sentinel-1-image-pairs)
3. [Pre-processing](#3-pre-processing)
4. [Common analysis grid](#4-common-analysis-grid)
5. [Flood extent: main method](#5-flood-extent-main-method)
6. [Alternative methods compared](#6-alternative-methods-compared)
7. [Validation](#7-validation)
8. [Flood depth](#8-flood-depth)
9. [Building exposure](#9-building-exposure)
10. [Extent time series and maximum extent](#10-extent-time-series-and-maximum-extent)
11. [Limitations](#11-limitations)
12. [Workflow and outputs](#12-workflow-and-outputs)
13. [Data sources](#data-sources)
14. [References](#references)

---

## 1. Study area and event

Storm Daniel produced extreme rainfall over central Greece on 4–7 September 2023. Rivers in the Pineios basin overflowed across the Thessaly plain, and some areas stayed under water for weeks. The Copernicus Emergency Management Service (EMS) activated Rapid Mapping on 5 September (activation **EMSR692**) and mapped the flood repeatedly from optical and radar imagery.

**Study area:**
- **Extent:** 21.74–22.93 °E, 39.16–39.95 °N. This is the union of EMS areas of interest AOI02 Palamas, AOI03 Larissa, AOI04 Stefanovikio and AOI05 Karditsa: the four areas with same-day, independent optical references.
- **Content:** most of the flooded plain, plus the surrounding hills and mountains. The steep ground is masked out (Section 5).

## 2. Sentinel-1 image pairs

Each flood date is analysed as a **pair**: the flood-date Sentinel-1 image and a "before" image from the **same relative orbit (track)**.
- **Why the same track:** images from the same track view the ground with the same geometry (incidence angle and look direction), so differences between them come from changes on the ground.
- **Never mixed:** images from different tracks are never combined within a pair.

| Pair | Flood image (UTC) | Before image | Track | Direction |
|---|---|---|---|---|
| 6 Sep | 2023-09-06 04:39 | 2023-08-25 | 80 | descending |
| **7 Sep** (largest extent) | 2023-09-07 16:24 | 2023-08-26 | 102 | ascending |
| **12 Sep** | 2023-09-12 16:32 | 2023-08-31 | 175 | ascending |
| 18 Sep | 2023-09-18 04:39 | 2023-08-25 | 80 | descending |
| 19 Sep | 2023-09-19 16:24 | 2023-08-26 | 102 | ascending |

All images are Sentinel-1A IW GRD (high resolution, VV+VH), downloaded from the Copernicus Data Space Ecosystem (`scripts/run_processing.py`).

**Frames and slice assembly.**
- **What a frame is:** Sentinel-1 records a continuous strip along its orbit, and ESA distributes it in consecutive "frames" of about 25 seconds.
- **The problem:** on every track used here, the frame boundary crosses the study area, so a single frame would miss 40–60 % of it.
- **The fix:** every frame of the pass that intersects the area is downloaded (always two consecutive frames of the same datatake: same satellite, orbit and minute), and the frames are joined with SNAP Slice Assembly before processing.
- **Why this is valid:** joining reconstructs the original strip. It is not a mosaic of different acquisitions.
- **Check before use:** catalogue coverage of the study area is checked for every pass before downloading (`scripts/check_scenes.py`): 89–98 % per pass.

## 3. Pre-processing

Each pass is processed in ESA SNAP via pyroSAR (`src/pipeline/process.py`):
1. GRD border-noise removal and thermal-noise removal.
2. Slice assembly (joining the frames).
3. Precise orbit file.
4. Radiometric calibration, then **terrain flattening** to γ⁰ (gamma-nought). This removes the brightness effect of slopes facing towards or away from the sensor.
5. Range-Doppler terrain correction on the SRTM 1-arc-second DEM, at **20 m** pixel spacing, in **UTM zone 34N (EPSG:32634)**.
6. Conversion to **dB**. No speckle filter at this stage.

**Cropping:** passes are cropped to the study area inside SNAP, except **track 175**. For that track SNAP's geographic subset returned an all-zero product; processing the full frames works, and the common grid (Section 4) does the cropping instead. As a safeguard, the runner checks every output for missing or all-zero data and reports failures (`output_problems` in `process.py`).

## 4. Common analysis grid

Outputs for different dates start at slightly different map positions, often tens of metres apart. Subtracting two rasters pixel by pixel when their grids are misaligned creates false change along every edge.

So every raster in the analysis is **resampled by map coordinates onto one grid** (`src/pipeline/grid.py`):
- **Extent:** the study area in UTM 34N, with edges snapped to multiples of 20 m: x 563,200–666,760 m, y 4,334,780–4,424,000 m, giving 5178 × 4461 pixels.
- **Rasters included:** backscatter, masks, DEM and depth.
- **Resampling:** bilinear for continuous data (backscatter, DEM); nearest neighbour for categories and masks.

## 5. Flood extent: main method

**Method name in the code:** `unspider_vv_settle` (`src/pipeline/methods.py`).

### 5.1 The UN-SPIDER change rule

This follows the UN-SPIDER Recommended Practice for flood mapping with Sentinel-1:
1. **Smooth:** take a circular mean of the before and after VV images (dB) over a window 5 cells across (radius 2 cells, 40 m), to reduce speckle. UN-SPIDER specifies a 50 m circle; on a 20 m grid the nearest whole-cell circular window, and the one available in QGIS (GRASS `r.neighbors`), has a 40 m radius.
2. **Divide:** after ÷ before.
3. **Threshold:** flag pixels where the ratio is **> 1.25**.

**What the ratio means:** land backscatter is negative in dB. A ratio above 1.25 means the after value is at least 25 % more negative, i.e. clearly darker, which is what calm water does.

**Where the 1.25 comes from:** UN-SPIDER states it was chosen "through trial and error" and may be adjusted. It is used unchanged, so the method is **reference-free**: no local reference or training data is used.

**Bright pixels:** pixels whose smoothed before value is 0 dB or brighter are not classified. For them a ratio above 1.25 would mean the pixel got brighter.

**Brightness dependence:** because the rule divides dB values rather than taking their difference (the more common log-ratio change operator), the darkening it requires depends on the before value: about 2 dB for a pixel at −8 dB, about 5 dB at −20 dB. Already-bright pixels therefore need only a small drop to pass, which is the source of the false detections in settlements (Section 5.3). The published rule is kept unchanged for transparency and reproducibility; a minimum-drop condition would be the natural refinement.

**VV, not VH:** VV is used because it scored better than VH with this rule on most dates (Section 6).

![Before, after and change around Palamas](../outputs/figures/fig03_backscatter_change_palamas.png)

*Figure M1. VV backscatter before (26 August) and after (7 September) the flood near Palamas, and the backscatter decrease. Flooded fields become dark; the orange outline marks the mapped flood extent.*

### 5.2 Masks and clean-up

| Step | Rule | Why |
|---|---|---|
| Permanent water | JRC Global Surface Water occurrence ≥ 75 % (1984–2021) | Rivers and lakes are water before and after; they are not flood |
| Steep slopes | Slope > 5° from SRTM 1″ (the tiles SNAP uses for terrain correction), smoothed (Gaussian, σ = 2 px) before computing slope | Floodwater does not persist on slopes. 5° keeps embankments and river banks, which a stricter threshold removed. 44 % of the study area is masked |
| No data | Pixels without a valid before or after value | Outside the radar swath |
| **Settlements** | Cells where ≥ 15 % of the cells in a circular window 11 cells across (radius 100 m) touch a building footprint (4.8 % of the area) | See 5.3 |
| Minimum patch | Patches of fewer than 12 pixels (0.5 ha), 4-connected, removed; holes of the same size filled | Isolated specks are speckle or single changed fields |

### 5.3 Why settlements are masked

Towns appear very bright to radar: building walls and the ground form corner reflectors, with values close to 0 dB. Because the UN-SPIDER rule divides **dB values**, small changes in such bright pixels produce large ratios. In Larissa city, for example, a typical building pixel went from −3.4 dB to −5.0 dB (ratio 1.47), which passes the 1.25 test even though the city centre was not deeply flooded.

**Scale of the problem:**
- Without the mask, about 1,100 ha of "flood" was detected inside settlements on each of 7 and 12 September (1,092 ha and 1,158 ha).
- Most of the 12 Sep "flooded buildings" were in Larissa city.

**Effect of masking:**
- It removes these false detections.
- It changes the pooled validation scores only slightly (+0.004 IoU on 12 Sep), because the EMS areas are mostly rural.
- Flooding in towns is instead **inferred from terrain** in the depth step (Section 8.3) and reported separately.

The as-published rule (`unspider_vv`) is kept in the method comparison for transparency.

![Settlement mask, Larissa](../outputs/figures/fig06_settlement_mask_larissa.png)

*Figure M2. Flood detections in Larissa city on 12 September 2023, with and without the settlement mask.*

## 6. Alternative methods compared

There is no single standard method for SAR flood mapping; operational services use a handful of established approaches. All the methods below share the same images, masks (except GFM), minimum patch and validation, so differences come from the classification rule alone.

| Method | Type | Rule |
|---|---|---|
| UN-SPIDER VV / VH | fixed threshold, change detection | after ÷ before (dB) > 1.25, smoothed (40 m radius) |
| **UN-SPIDER VV, settlements masked** | fixed threshold, change detection | as above, plus the settlement mask (main method) |
| Otsu on change | unsupervised threshold, change detection | Otsu (1979) threshold on the decrease metric √(min(ΔVV,0)² + min(ΔVH,0)²), computed over the whole study area |
| Otsu on the after image (VV / VH) | unsupervised threshold, single image | water = darker than the Otsu threshold of the flood-date image |
| Copernicus GFM | operational service | ensemble of three algorithms (TU Wien, LIST, DLR); a pixel is flooded if at least 2 of 3 agree. Downloaded from the EODC STAC catalogue (GFM v3.1.0 archive) and scored as delivered, with its own masks |
| Calibrated | supervised calibration (upper bound) | the main method with its ratio threshold chosen to maximise pooled IoU against the EMS maps (1.05–2.00 in steps of 0.05). An upper bound for the main method; not usable without reference data |

**Pooled IoU against EMS:**

| Method | 12 Sep | 19 Sep | 18 Sep | 7 Sep\* | 6 Sep\* |
|---|---|---|---|---|---|
| **UN-SPIDER VV, settlements masked** | **0.561** | 0.406 | 0.181 | 0.720 | 0.428 |
| UN-SPIDER VV, as published | 0.557 | 0.402 | 0.170 | 0.715 | 0.427 |
| UN-SPIDER VH | 0.489 | 0.396 | 0.162 | 0.687 | 0.317 |
| Otsu on change (VV+VH) | 0.475 | 0.464 | 0.192 | 0.738 | 0.495 |
| Otsu on after image (VV) | 0.298 | 0.172 | 0.032 | 0.791 | 0.223 |
| Otsu on after image (VH) | 0.308 | 0.165 | 0.068 | 0.746 | 0.392 |
| Copernicus GFM | 0.476 | **0.540** | 0.103 | **0.832** | 0.227 |
| Main method, ratio calibrated (upper bound) | 0.561 (1.25) | 0.454 (1.40) | 0.223 (1.45) | 0.736 (1.35) | 0.428 (1.25) |

The calibrated row shows the IoU-optimal ratio in brackets.

\* 6 and 7 Sep are scored against EMS maps made from the same Sentinel-1 images, so those columns show agreement between methods, not accuracy.

What the comparison shows:
- **Single-image thresholding fails except at the peak.** Otsu's method needs two histogram peaks: water and land. Once the flood recedes, water is a small share of the image, so the threshold splits dry land instead. Precision is 3–36 % on 12, 18 and 19 Sep. Adding a before image (change detection) removes this failure.
- **The published threshold is close to optimal.** On 12 and 6 Sep the IoU-optimal ratio is the published 1.25 itself. On the other dates the optimum is 1.35–1.45, and tuning raises IoU by only 0.016–0.048. A locally tuned threshold therefore adds little to the reference-free rule.
- **GFM is very conservative.** Its precision is 0.71–0.98, but it detects only 11–23 % of the reference flood on 6 and 18 Sep.
- **Why the UN-SPIDER rule is the main method.** It is published, reference-free and can be reproduced step by step in QGIS. It scores highest on 12 Sep (the largest independent comparison), but Otsu on change scores higher on 19 Sep and about the same on 18 Sep.
- **No method wins on every date,** and every method scores poorly on 18 Sep. Inside the reference flood, VV decreased by only 2.4 dB on average that day, against about 7 dB on 19 Sep. The water had largely drained, or the surface was rough or vegetated.

## 7. Validation

### 7.1 References

| Pair | EMS product(s) | Source image | Independent? |
|---|---|---|---|
| 12 Sep | AOI02 MONIT01, AOI03 MONIT01, AOI04 MONIT01, AOI05 MONIT02 | SPOT-6/7, 12 Sep ~08:54 | yes (~7.5 h earlier) |
| 19 Sep | AOI02 MONIT05, AOI03 MONIT05, AOI04 MONIT04 | WorldView-2, 19 Sep ~09:30 | yes (~7 h earlier) |
| 18 Sep | AOI05 MONIT05 | WorldView-2, 18 Sep 10:08 | yes (~5.5 h later) |
| 7 Sep | AOI01 MONIT02 | Sentinel-1, 7 Sep 16:25 | **no**: same image |
| 6 Sep | AOI01 MONIT01 | Sentinel-1, 6 Sep 04:39 | **no**: same image |

Matching acquisition times matters: floods recede within hours to days, and a reference from a different day mostly measures the change between the two dates.

![Acquisition timeline](../outputs/figures/fig09_acquisition_timeline.png)

*Figure M4. Sentinel-1 acquisitions and Copernicus EMS reference images.*

### 7.2 Scoring domain

Each reference is scored only:
- inside its **area of interest**;
- outside image-footprint polygons marked **"Not Analysed"** (clouds or no data);
- where **Sentinel-1 has valid data** on that date.

Pixels EMS did not map are therefore never counted as errors.

**"Flood trace" excluded:** polygons labelled "Flood trace" (mud and debris left by receded water) are excluded from the reference flood. They mark where water had been, not water at image time. As a diagnostic, the share of false alarms that fall on flood-trace ground is reported.

### 7.3 Results (main method)

| Pair | Reference | IoU | Precision | Recall |
|---|---|---|---|---|
| 12 Sep | AOI02 Palamas | 0.554 | 0.762 | 0.670 |
| 12 Sep | AOI03 Larissa | 0.567 | 0.889 | 0.610 |
| 12 Sep | AOI04 Stefanovikio† | 0.750 | 0.892 | 0.825 |
| 12 Sep | AOI05 Karditsa | 0.495 | 0.859 | 0.538 |
| **12 Sep** | **pooled** | **0.561** | **0.837** | **0.629** |
| 19 Sep | AOI02 Palamas | 0.202 | 0.210 | 0.836 |
| 19 Sep | AOI03 Larissa | 0.340 | 0.705 | 0.397 |
| 19 Sep | AOI04 Stefanovikio | 0.544 | 0.598 | 0.858 |
| 19 Sep | pooled | 0.406 | 0.475 | 0.737 |
| 18 Sep | AOI05 Karditsa | 0.181 | 0.245 | 0.413 |

† Only 27 % of AOI04 was imaged by Sentinel-1 track 175 on 12 Sep.

**Understanding the misses (12 Sep).** The backscatter change was measured as the VV+VH decrease, for reference flood pixels the main method missed:

| Share of missed pixels | Palamas | All four areas |
|---|---|---|
| Clear but smaller drop (4–8 dB) | 10 % | 10–21 % |
| Small drop (1–4 dB) | 23 % | 23–40 % |
| **No drop at all** (< 1 dB, often brighter) | **66 %** | **36–66 %** |

The last group cannot be recovered by any threshold. The most likely causes are:
- flooded standing crops, where water and stems can form corner reflectors and brighten the signal;
- saturated ground that optical analysts mapped as flood.

Detection in built-up areas is lower than elsewhere: 20–29 % of the reference flood found, against 55–84 % elsewhere. The permanent-water and slope masks account for at most 8 % of the misses in any area (AOI04, where the edge of the plain meets steep ground).

**Understanding the false alarms.** In three of the four 12 Sep areas, 55–61 % of false alarms fall on EMS "flood trace" ground: places that had been flooded and were drying out. On 19 Sep in Palamas the share is 63 %, which explains much of that area's low precision.

## 8. Flood depth

### 8.1 Principle

SAR measures where water is, not how deep it is. Depth is estimated from terrain:
1. At the flood edge the water surface meets the ground, so the ground elevation along the edge gives the water level.
2. Inside the flood, depth = water level − ground elevation.

The ground elevation comes from **FABDEM v1-2**: Copernicus GLO-30 with forests and buildings removed, 1 arc-second. Removing buildings matters, because with roofs left in, villages would appear as hills. FABDEM is resampled bilinearly onto the analysis grid. Copernicus EMS also used FABDEM for its EMSR692 depth products.

### 8.2 Why FLEXTH rather than FwDET

The widely used **FwDET** approach was implemented first (Cohen et al. 2019): each flooded pixel takes the elevation of its single nearest edge pixel.

**What went wrong:** on these radar flood maps it underestimated badly. The median depth over the 7 Sep flood was 0.04 m. On 12 Sep in the Larissa area, pixels that EMS put deeper than 2.4 m read about 0.2 m. The radar flood map is patchy, so many small flood patches each have an "edge" in a local low spot, which drags the water level down. The FwDET authors themselves note higher uncertainty for fragmented flood domains.

**Method adopted:** **FLEXTH** (Betterle & Salamon 2024; EC Joint Research Centre). It is designed for satellite flood maps:
- **Gap closing:** it first closes small gaps in the flood map, up to 0.1 km².
- **Edge filtering:** it uses only informative edges, i.e. flood against dry, valid ground. It ignores edges against permanent water or masked areas, and edge pixels steeper than a gradient of 0.1.
- **Weighted water level:** each flooded pixel's water level is the **inverse-distance-weighted mean of up to 200 edge pixels**, so a single unrepresentative edge has little influence.
- **Small patches:** where a flood patch has fewer than 10 valid edge pixels, its water level is the 98th percentile of ground elevation inside it.

The FLEXTH script (v1.3, EUPL 1.2) is run **unmodified with its default parameters**, which are designed for 20 m flood maps (`src/pipeline/flexth.py`).

**Comparison with EMS depth, 12 Sep.** Here **bias** is the average difference from EMS and **r** is the correlation between the two depth patterns (1 = identical). Both methods were run on the main method's radar-detected flood (without the built-up expansion of 8.3), with the EMS 0.15 m floor applied (`scripts/compare_depth.py`):

| EMS area | FLEXTH bias | FLEXTH r | FwDET bias | FwDET r |
|---|---|---|---|---|
| AOI02 Palamas | +0.04 m | 0.63 | −0.44 m | 0.48 |
| AOI03 Larissa | −0.43 m | 0.73 | −1.06 m | 0.40 |
| AOI04 Stefanovikio | −0.19 m | 0.64 | −0.62 m | 0.31 |
| AOI05 Karditsa | +0.19 m | 0.35 | 0.00 m | 0.22 |

EMS depth is itself a DEM-based model drawn on its own flood outline, not measured depth. The comparison shows consistency between two independent modelling attempts, not accuracy.

![Depth methods compared](../outputs/figures/fig07_depth_methods_palamas.png)

*Figure M3. Water depth from FwDET and FLEXTH on the same flood map, alongside the Copernicus EMS depth product, Palamas area, 12 September 2023.*

### 8.3 Water in built-up areas (flood expansion)

Flooding between buildings does not reliably darken the signal, and dense settlements are masked from detection (Section 5.3). FLEXTH can spread water from a mapped flood into a "no-data" (exclusion) mask, wherever:
- the ground there is lower than the nearby water level, and
- it is within a distance limit that grows with the size of the flood (10 km maximum).

**The exclusion mask:** all 20 m cells within **2 cells (40 m)** of a building footprint (a circular window 5 cells across), roughly a street plus a row of houses, excluding cells already mapped as flood. Water spread this way is labelled **inferred** and kept separate from **observed** (radar-detected) flood in every output.

| Peak flood, 7 Sep | Area | Median depth | 90th percentile |
|---|---|---|---|
| Observed by radar | 65,362 ha | 0.58 m | 1.85 m |
| Inferred in built-up areas | 8,574 ha | 0.32 m | 1.07 m |

For 12 Sep: 30,208 ha observed (median 0.43 m) and 3,197 ha inferred (median 0.32 m).

### 8.4 Plausibility check against reported depths

Few verified depth reports exist for named places. They include:
- Metamorfosi "under five metres of water for several days" (Swedish Institutes at Athens and Rome, *Opuscula* 17, 2024);
- about 4 m according to a resident quoted in the press;
- "up to 4 m in many areas" (*Water* 16(7), 980, 2024).

Within 1 km of Metamorfosi, the 7 Sep building depths have a median of 0.4 m and a maximum of 2.6 m. EMS's 7 Sep depth there peaks at about 2 m. **Both terrain-based estimates underestimate village depths by metres.** Likely reasons:
- the reports describe the peak, possibly before the 16:24 UTC acquisition;
- the 30 m DEM smooths out the low spots where water is deepest;
- inside villages there are no radar-visible flood edges to set the water level from.

Depths are therefore presented in bands, as indicative values.

## 9. Building exposure

**Footprints:** Microsoft Global ML Building Footprints. 361,851 buildings have their centre in the study area. In a coverage test of flooded villages, Microsoft had far better coverage than OpenStreetMap: for example, 659 against 6 buildings in Vlochos.

**Sampling:** each building is sampled at its **centre point** on the depth and origin rasters (`src/pipeline/exposure.py`). Most footprints are smaller than one 20 m pixel, so one sample per building is appropriate. It is also exactly what QGIS's *Sample raster values* does on building centroids, so the scripted and manual workflows give identical counts.

**Depth bands:** < 0.6 m, 0.6–1.5 m, 1.5–2.4 m and > 2.4 m (about 2, 5 and 8 ft). A depth exactly on a boundary goes to the deeper band.

**Source:**
- **observed:** the building's cell is radar-detected flood;
- **inferred:** its cell was filled by FLEXTH expansion in a built-up area.

| 7 Sep | < 0.6 m | 0.6–1.5 m | 1.5–2.4 m | > 2.4 m | Total |
|---|---|---|---|---|---|
| Observed | 1,160 | 916 | 259 | 81 | 2,416 |
| Inferred | 14,113 | 5,576 | 695 | 97 | 20,481 |
| **Total** | **15,273** | **6,492** | **954** | **178** | **22,897** |

On 12 Sep: 3,861 buildings (1,000 observed, 2,861 inferred).

**Read the split carefully.** Nearly nine in ten flooded buildings on 7 Sep are *inferred*. That reflects the limits of the change rule in towns (Section 5.3), not a choice of emphasis. Because terrain-based depths are also underestimated in villages (Section 8.4), the shallowest band is likely over-represented. It also makes the building count depend strongly on the terrain step and the 40 m built-up window.

## 10. Extent time series and maximum extent

`scripts/run_extent_summary.py` reports the flooded area on each date (main method) and their union.

| Date (UTC) | Track | Flooded area | Share of study area imaged |
|---|---|---|---|
| 6 Sep 04:39 | 80 desc | 16,116 ha | 84 % |
| 7 Sep 16:24 | 102 asc | 65,365 ha | 90 % |
| 12 Sep 16:32 | 175 asc | 30,213 ha | 79 % |
| 18 Sep 04:39 | 80 desc | 27,237 ha | 84 % |
| 19 Sep 16:24 | 102 asc | 26,750 ha | 90 % |

**Comparing dates:** the three tracks differ in the share of the study area imaged, in viewing geometry (incidence angle varies across each swath) and in time of day (04:39 descending, 16:24 ascending; wind roughening of water can differ). Areas from the same track are directly comparable: 7 → 19 Sep (65,365 → 26,750 ha) and 6 → 18 Sep. The 12 Sep total is lower partly because only 79 % of the area was imaged.

**Maximum extent, two versions:**
- **Maximum extent: 75,738 ha** (`max_extent.tif`). Flooded on 7 Sep (the largest extent), or on at least two dates. This drops single-date detections on other dates, which are the most likely false alarms. It is the figure quoted as the maximum extent. Two weaker dates can still confirm each other: 18 and 19 Sep both include drying ground ("flood trace"), so part of the extra area may be wet ground rather than open water.
- **Union (upper bound): 100,125 ha** (`max_extent_union.tif`). Every pixel flooded on any date. Of this, 57,236 ha were flooded on only one date, and some of it comes from false alarms on the weaker dates (precision 0.245 on 18 Sep).

For comparison, other published estimates of the total flooded area are about 949 km² and 814 km² (see references).

## 11. Limitations

- **Urban areas and vegetation.**
  - **Towns:** radar detections in towns are masked, and town flooding is inferred from terrain only. Interferometric coherence (from SLC data), an established route to urban flood detection, is not used.
  - **Crops:** water under standing crops can brighten the signal and is often missed.
- **Baseline.** Each pair uses a single same-track before image, 12–24 days earlier. Other changes in that interval, such as harvesting or ploughing, can also lower backscatter. A multi-date seasonal baseline would reduce such false alarms.
- **Depth accuracy.**
  - **DEM:** FABDEM's 30 m resolution and vertical error (mean absolute error about 1.1 m in built-up areas; Hawker et al. 2022) are comparable to shallow flood depths.
  - **Villages:** depths are underestimated there.
  - **Minimum value:** FLEXTH assigns a nominal 10 cm where its water level falls below the ground inside a mapped flood, so no flooded pixel reports 0 m.
- **Timing.** Sentinel-1 revisits are days apart. The image with the largest detected extent (7 Sep 16:24 UTC) may have missed the highest water in places.
- **Reference data.**
  - EMS optical maps have their own errors, such as wet ground mapped as flood.
  - Clouds left 28–34 % of AOI05 unmapped on 12 and 18 Sep.
  - Two of the five comparisons (6 and 7 Sep) are not independent.
- **Resolution.** 20 m pixels and the 40 m-radius smoothing window blur narrow channels, streets and individual buildings. Higher-resolution, more frequent SAR addresses the resolution and timing limits.
- **Parameter choices.** The UN-SPIDER ratio (1.25) and FLEXTH settings are published defaults. These choices are ours:
  - the settlement mask: 15 % of cells within a 100 m radius;
  - the built-up window: 40 m radius;
  - the smoothing window: 40 m radius, the nearest whole-cell circle to UN-SPIDER's 50 m;
  - the minimum patch: 0.5 ha.

## 12. Workflow and outputs

The scripted workflow (README, *Running the workflow*) runs in this order:
1. **Analysis, per date** (`scripts/run_analysis.py`, `src/pipeline/methods.py`):
   - align the image pair and build the masks once;
   - map every method;
   - score them identically.

   It writes `data/validation/validation_<date>.json` (all methods, the calibration sweep, reference metadata) and `data/validation/method_comparison.csv`.
2. **Depth** (`scripts/run_flexth.py`), in two runs:
   - inside the radar-detected flood only, used for the comparison in 8.2;
   - with built-up expansion, used for exposure and products.
3. **Exposure** (`scripts/run_exposure.py`).
4. **Extent summary** (`scripts/run_extent_summary.py`).
5. **Product export** (`scripts/export_products.py`).

The deliverables in `outputs/products/` are:
- **flood extent per date and maximum extent:** GeoPackage;
- **water depth:** Cloud-Optimised GeoTIFF, integer centimetres;
- **flood origin:** observed or inferred;
- **flooded buildings:** depth, band and source;
- **summary tables:** CSV.

The circular windows follow the GRASS `r.neighbors` definition (radius = size ÷ 2, rounded down), so the manual QGIS workflow reproduces the scripted masks cell for cell.

## Data sources

| Data | Source | Licence |
|---|---|---|
| Sentinel-1 IW GRD | Copernicus Data Space Ecosystem, https://dataspace.copernicus.eu | Copernicus open licence |
| EMSR692 Rapid Mapping products | https://rapidmapping.emergency.copernicus.eu/EMSR692/ | © European Union, Copernicus EMS |
| GFM ensemble flood extent | EODC STAC, https://stac.eodc.eu/api/v1/collections/GFM | CC BY 4.0 |
| JRC Global Surface Water occurrence v1.4 | https://global-surface-water.appspot.com/download | Copernicus / JRC |
| SRTM 1″ (slope mask, SNAP terrain correction) | NASA / USGS via ESA SNAP auxiliary data | public domain |
| FABDEM v1-2 | University of Bristol, https://data.bris.ac.uk/datasets/s5hqmjcdj8yo2ibzi9b4ew3sn/ | CC BY-NC-SA 4.0 |
| Microsoft Global ML Building Footprints | https://github.com/microsoft/GlobalMLBuildingFootprints | ODbL |
| FLEXTH (v1.3) | https://code.europa.eu/floods/floods-river/flexth | EUPL 1.2 |
| Natural Earth admin 0 (110 m) | https://www.naturalearthdata.com | public domain |

## References

- Betterle, A. & Salamon, P. (2024). Water depth estimate and flood extent enhancement for satellite-based inundation maps. *Natural Hazards and Earth System Sciences*, 24, 2817–2836. https://doi.org/10.5194/nhess-24-2817-2024
- Cohen, S. et al. (2019). The Floodwater Depth Estimation Tool (FwDET v2.0) for improved remote sensing analysis of coastal flooding. *Natural Hazards and Earth System Sciences*, 19, 2053–2065. https://doi.org/10.5194/nhess-19-2053-2019
- Copernicus Emergency Management Service. Global Flood Monitoring Product User Manual (v20231005).
- Hawker, L. et al. (2022). A 30 m global map of elevation with forests and buildings removed. *Environmental Research Letters*, 17, 024016.
- Otsu, N. (1979). A threshold selection method from gray-level histograms. *IEEE Transactions on Systems, Man, and Cybernetics*, 9(1), 62–66.
- Pekel, J.-F. et al. (2016). High-resolution mapping of global surface water and its long-term changes. *Nature*, 540, 418–422.
- UN-SPIDER. Recommended Practice: Flood Mapping and Damage Assessment Using Sentinel-1 SAR Data in Google Earth Engine. https://un-spider.org/advisory-support/recommended-practices/recommended-practice-google-earth-engine-flood-mapping
- *Post-Analysis of Daniel Extreme Flood Event in Thessaly, Central Greece: Practical Lessons and the Value of State-of-the-Art Water-Monitoring Networks.* *Water* 16(7), 980 (2024). https://www.mdpi.com/2073-4441/16/7/980
- *Mapping of Flood Impacts Caused by the September 2023 Storm Daniel in Thessaly's Plain (Greece) with the Use of Remote Sensing Satellite Data.* *Remote Sensing* 17(10), 1750 (2025). https://doi.org/10.3390/rs17101750
- *Opuscula: Annual of the Swedish Institutes at Athens and Rome* 17 (2024).
