# Storm Daniel floods, Thessaly (Greece), September 2023: flood extent, depth and building exposure from Sentinel-1

**One-page summary: [poster (PDF)](docs/poster.pdf)**

Storm Daniel brought record rainfall to central Greece on 4–7 September 2023, flooding large parts of the Thessaly plain. This project maps the event using freely available Sentinel-1 synthetic aperture radar (SAR) imagery and Copernicus data. It produces:

- **flood extent** on five dates between 6 and 19 September, and the maximum flood extent;
- **flood depth** on the date of the largest detected extent, estimated from terrain;
- **building exposure**, as counts of flooded buildings by depth band;
- **validation** against independent Copernicus Emergency Management Service (EMS) flood maps.

Several established flood-mapping methods are also compared on the same data. The workflow is implemented in Python and was reproduced manually in QGIS, including a Graphical Modeler model; the QGIS project, model and layers are in [`qgis/`](qgis/README.md).

![Estimated flood depth and flooded buildings, 7 September 2023](outputs/figures/fig01_depth_buildings_20230907.png)

*Figure 1. Estimated water depth and flooded buildings on the date of the largest detected extent (7 September 2023, 16:24 UTC). Filled markers are buildings where Sentinel-1 detected floodwater; hollow markers are buildings in built-up areas where flooding was inferred from terrain.*

## Key results

| Measure | Value |
|---|---|
| **Flood extent detected by Sentinel-1**, 7 Sep 16:24 UTC | **654 km²** |
| Additional flooding inferred in built-up areas | 86 km² |
| Maximum flood extent, 6–19 Sep | 757 km² |
| Median estimated depth in the detected flood, 7 Sep | 0.58 m (90th percentile 1.85 m) |
| **Flooded buildings, 7 Sep** | **22,897** |
| – by depth: < 0.6 m / 0.6–1.5 m / 1.5–2.4 m / > 2.4 m | 15,273 / 6,492 / 954 / 178 |
| – detected by radar / inferred in built-up areas | 2,416 / 20,481 |
| **Validation, 12 Sep**: four EMS areas, optical reference acquired the same day | **IoU 0.561**, precision 0.837, recall 0.629 |

**Validation metrics:**
- **IoU** (intersection over union): the overlap between the mapped flood and the reference, divided by their combined area. A value of 1 is a perfect match.
- **Precision:** the share of mapped flood that the reference confirms.
- **Recall:** the share of the reference flood that was detected.

All values are estimates. The main sources of uncertainty are described under [Limitations](#limitations).

## Method summary

1. **Imagery.** Each flood date is paired with a pre-event Sentinel-1 image from the same relative orbit, acquired 12–24 days earlier. Images from the same orbit share the same viewing geometry, so differences between them reflect changes on the ground. Both images are calibrated and terrain-corrected in ESA SNAP to γ⁰ backscatter at 20 m resolution, then resampled onto a common grid.
2. **Flood extent.** Calm open water reflects the radar signal away from the sensor, so flooded land appears darker than before the event. Pixels are classified as flooded using the UN-SPIDER Recommended Practice change rule: after smoothing both images with a circular mean (40 m radius), the ratio of the post-event to the pre-event backscatter, both in dB, is greater than 1.25. Four masks are then applied:
   - permanent water;
   - slopes steeper than 5°;
   - patches smaller than 0.5 ha;
   - dense settlements, where the change rule produces false detections.
3. **Flood depth.** Along the flood edge the water surface meets the ground, so terrain elevation at the edge approximates the water level. The FLEXTH tool (European Commission Joint Research Centre) derives the water level from many edge points on the FABDEM terrain model and computes depth as water level minus ground elevation. Dense settlements are excluded from detection, so FLEXTH also extends the flood into built-up areas where the terrain lies below the adjacent water level. These areas are reported separately as *inferred*.
4. **Building exposure.** Each Microsoft Global ML building footprint is sampled at its centre point and assigned to a depth band: < 0.6, 0.6–1.5, 1.5–2.4 or > 2.4 m (approximately 2, 5 and 8 ft).
5. **Validation.** Flood maps are compared with Copernicus EMS delineations derived from optical imagery acquired on the same day. Only areas that EMS analysed are scored: cloud-free parts of its area of interest that Sentinel-1 also imaged.

The complete methodology, with every parameter, the reasoning behind each decision and further figures, is given in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Results

### Flood extent over time

![Flood extent over time](outputs/figures/fig02_extent_timeseries.png)

*Figure 2. Flood extent on each Sentinel-1 date, and flooded area over time.*

- **Recession:** the largest extent detected was approximately 650 km², on 7 September. It fell to approximately 300 km² on 12 September and 270 km² on 18–19 September.
- **Coverage:** the dates come from three relative orbits, which image between 79 % and 90 % of the study area and view it from different angles and at different times of day. Dates from the same orbit are directly comparable: 7 and 19 September (650 → 270 km²), and 6 and 18 September. The 12 September total is lower partly because less of the area was imaged.
- **Maximum flood extent (757 km²):** land detected as flooded on 7 September or on at least two dates.
- **Union of all dates (1,001 km²):** an upper bound, because it also accumulates false detections from the lower-quality dates.

### Validation against Copernicus EMS

![Agreement map, Palamas, 12 September](outputs/figures/fig04_validation_palamas_20230912.png)

*Figure 3. Agreement between the Sentinel-1 flood map and the Copernicus EMS delineation for the Palamas area, 12 September 2023.*

| Date | Reference | IoU | Precision | Recall |
|---|---|---|---|---|
| **12 Sep** | 4 EMS areas, SPOT-6/7, same day | **0.561** | 0.837 | 0.629 |
| **19 Sep** | 3 EMS areas, WorldView-2, same day | 0.406 | 0.475 | 0.737 |
| **18 Sep** | 1 EMS area, WorldView-2, same day | 0.181 | 0.245 | 0.413 |
| 7 Sep | EMS map derived from the same Sentinel-1 image | 0.720 | 0.756 | 0.938 |
| 6 Sep | EMS map derived from the same Sentinel-1 image | 0.428 | 0.585 | 0.615 |

**Independence:** only the 12, 18 and 19 September comparisons are independent. EMS derived its 6 and 7 September maps from the same Sentinel-1 acquisitions, so those rows measure agreement between two methods rather than accuracy.

**What the 12 September results show:**
- **High precision:** most areas mapped as flooded are confirmed by the reference.
- **Misses:** most missed flooding lies in fields that show no backscatter decrease at all. That is consistent with flooded standing crops, where water and stems together can brighten the signal, or with saturated ground mapped as flood in the optical imagery.
- **False detections:** in three of the four areas, 55–61 % of false detections fall on ground that EMS classifies as "flood trace", i.e. recently drained.

### Comparison of flood-mapping methods

![Method comparison](outputs/figures/fig05_method_comparison.png)

*Figure 4. IoU against Copernicus EMS for each method and date. All methods except the last are reference-free: they use either a fixed published threshold or an unsupervised (automatic) threshold derived from the image itself. The last row tunes the main method's ratio threshold against EMS, and is an upper bound for that method.*

SAR flood mapping has no single standard method; operational services use several established approaches. The following were therefore applied to the same images and scored identically:
- UN-SPIDER change rule (VV and VH);
- Otsu thresholding of the change image;
- Otsu thresholding of the post-event image alone (VV and VH);
- the Copernicus Global Flood Monitoring (GFM) automated product;
- the main method with its ratio threshold calibrated against EMS.

Four findings:
- **Single-image thresholding is unreliable.** Otsu thresholding of the post-event image performs well only at the flood peak, when water occupies a large share of the image. On later dates the histogram has a single dominant mode (dry land), which the threshold then splits, misclassifying large areas of dry land as water.
- **Change detection is robust.** Including a pre-event image removes most of these errors.
- **The published threshold is close to optimal.** On 12 September the best-scoring ratio is the published value of 1.25 itself. On the other independent dates, tuning the ratio against EMS (to 1.40–1.45) raises IoU by at most 0.05.
- **No method performs best on every date.** All methods score poorly on 18 September, when the backscatter decrease over the reference flood was weak. The UN-SPIDER rule is used as the main method because it is published, reference-free and reproducible step by step in QGIS. It scores highest on 12 September, while Otsu thresholding of the change image scores higher on 19 September.

### Building exposure

![Buildings by depth band](outputs/figures/fig08_buildings_by_depth_band.png)

*Figure 5. Flooded buildings by depth band on 7 and 12 September, split into buildings where flooding was detected by radar and buildings in inferred built-up flooding.*

**Inferred flooding:** most flooded buildings lie in built-up areas, where the change rule does not detect flooding directly.
- Radar detections are excluded in dense settlements, because the bright returns there produce false detections with the UN-SPIDER ratio.
- Flooding in these areas is inferred from terrain by FLEXTH instead.

**Depth:** FLEXTH was chosen over the simpler FwDET method because it matches the Copernicus EMS depth pattern much more closely on these fragmented SAR flood maps.

Both points are illustrated in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Limitations

- **Urban areas and vegetation.** Flooding between buildings and beneath standing crops does not reliably darken the signal, so the change rule does not detect it well.
  - **Settlements:** flooding is inferred from terrain only. These inferred areas account for most flooded buildings: 20,481 of 22,897 on 7 September. Interferometric coherence (from SLC data), an established route to urban flood detection, is not used.
  - **Crops:** flooded crops are often missed.
- **Baseline.** Each flood image is compared with a single same-orbit image from 12–24 days earlier. Other changes in that interval, such as harvesting, can also lower backscatter; a multi-date seasonal baseline would reduce such false detections.
- **Depth accuracy.** Depths derive from a 30 m terrain model (FABDEM; mean absolute vertical error about 1.1 m in built-up areas, Hawker et al. 2022), comparable to many flood depths.
  - **Villages:** depths are underestimated. Metamorfosi was reported to be under 4–5 m of water; the estimates within 1 km of the village are a median of 0.4 m and a maximum of 2.6 m. The EMS depth product shows the same pattern.
  - **How to use the depths:** treat them as indicative depth bands rather than precise values.
- **Acquisition timing.** Sentinel-1 revisits the area every few days, whereas flood levels change within hours. The image with the largest detected extent (7 September, 16:24 UTC) may post-date the maximum water level in places.
- **Reference data.**
  - Optical reference maps contain their own errors.
  - Cloud cover left 28–34 % of the Karditsa area unanalysed on 12 and 18 September.
  - Sentinel-1 imaged only 27 % of the Stefanovikio area on 12 September.
- **Spatial resolution.** With 20 m pixels and a 40 m-radius smoothing window, narrow channels, streets and individual buildings are not resolved. Higher-resolution, more frequent SAR addresses the resolution and timing limits.

## Outputs

`scripts/export_products.py` writes the deliverables to `outputs/products/`:

| File | Content |
|---|---|
| `flood_extent_<date>.gpkg` | Radar-detected flood polygons per date, with area (ha) |
| `max_extent.gpkg` | Maximum flood extent |
| `depth_<date>_cm.tif` | Water depth (Cloud-Optimised GeoTIFF, integer centimetres), 7 and 12 Sep |
| `flood_origin_<date>.tif` | 1 = flooding detected by radar, 2 = inferred in built-up areas |
| `buildings_<date>.gpkg` | Flooded building footprints with depth, depth band and source |
| `extent_timeseries.csv`, `exposure_by_band.csv`, `validation_main_method.csv` | Summary tables |

The CSV tables are version-controlled. The GeoPackages and GeoTIFFs (about 40 MB) are regenerated by the workflow.

## Repository structure

```
config/pipeline_config.yaml   study area, image pairs, reference products, method parameters
src/pipeline/                 download, processing (SNAP), grid, change (inputs and masks),
                              methods (flood mapping per pair), validate (scoring), terrain,
                              depth (FwDET comparison, DEM), flexth (FLEXTH interface), exposure
scripts/                      workflow steps (see below)
tests/unit/                   unit tests (pytest)
outputs/figures/              figures
outputs/products/             deliverables
data/validation/              per-date validation summaries and the method comparison table
docs/METHODOLOGY.md           full methodology
qgis/                         QGIS reproduction: project, Graphical Modeler model, layers
```

## Running the workflow

Requirements:
- Python 3.11 or later, with the packages in `requirements.txt`;
- ESA SNAP 9 or later (`gpt` available on the system);
- a Copernicus Data Space Ecosystem account, with credentials stored in `config/.env` as `CDSE_USER` and `CDSE_PASSWORD`. This file is excluded from version control.

All method parameters are set in the `method` section of `config/pipeline_config.yaml`.

```bash
python scripts/download_external.py     # FABDEM, building footprints, FLEXTH, Natural Earth
python scripts/fetch_ems.py             # Copernicus EMS EMSR692 reference products
python scripts/download_jrc.py          # JRC Global Surface Water occurrence
python scripts/check_scenes.py          # Sentinel-1 coverage check for every pass
python scripts/run_processing.py        # download and geocode all passes (several hours; SNAP)
python scripts/run_analysis.py          # all flood-mapping methods and validation, per date
python scripts/run_flexth.py            # water depth (FLEXTH)
python scripts/compare_depth.py         # FLEXTH and FwDET compared with EMS depth
python scripts/run_exposure.py          # flooded buildings by depth band
python scripts/run_extent_summary.py    # extent time series and maximum extent
python scripts/export_products.py       # deliverables in outputs/products/
python scripts/make_figures.py          # figures in outputs/figures/
```

Each external dataset is stored in its own folder under `data/external/`. The FLEXTH script is used unmodified; `run_flexth.py` supplies its input and output locations.

Testing: `pytest tests/unit` and `flake8 src scripts tests`. Continuous integration runs both, together with a Docker build test.

## Data sources and credits

- Contains modified Copernicus Sentinel data (2023), processed with ESA SNAP via pyroSAR.
- Copernicus Emergency Management Service, © European Union: Rapid Mapping activation EMSR692; Global Flood Monitoring (GFM).
- FABDEM v1-2 (Hawker et al., 2022), University of Bristol, CC BY-NC-SA 4.0.
- Microsoft Global ML Building Footprints, ODbL.
- JRC Global Surface Water (Pekel et al., 2016).
- FLEXTH: Betterle, A. & Salamon, P. (2024). Water depth estimate and flood extent enhancement for satellite-based inundation maps. *Natural Hazards and Earth System Sciences*, 24, 2817–2836. Code: European Commission JRC, EUPL 1.2.
- UN-SPIDER Recommended Practice: Flood Mapping and Damage Assessment Using Sentinel-1 SAR Data in Google Earth Engine.
- Natural Earth (public domain).
