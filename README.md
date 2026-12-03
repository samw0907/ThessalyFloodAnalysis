# Storm Daniel floods, Thessaly (Greece), September 2023: flood extent, depth and building exposure from Sentinel-1

Storm Daniel brought record rainfall to central Greece on 4–7 September 2023, flooding large parts of the Thessaly plain. This project maps the event using freely available Sentinel-1 synthetic aperture radar (SAR) imagery and Copernicus data. It produces:

- **flood extent** on five dates between 6 and 19 September, and the maximum flood extent;
- **flood depth** at the flood peak, estimated from terrain;
- **building exposure**, as counts of flooded buildings by depth band;
- **validation** against independent Copernicus Emergency Management Service (EMS) flood maps.

Several established flood-mapping methods are also compared on the same data. The workflow is implemented in Python and is designed to be reproducible manually in QGIS.

![Estimated flood depth and flooded buildings, 7 September 2023](outputs/figures/fig01_depth_buildings_20230907.png)

*Figure 1. Estimated water depth and flooded buildings at the flood peak (7 September 2023, 16:24 UTC). Filled markers are buildings where Sentinel-1 detected floodwater; hollow markers are buildings in built-up areas where flooding was inferred from terrain.*

## Key results

| Measure | Value |
|---|---|
| **Flood extent detected by Sentinel-1**, 7 Sep 16:24 UTC | **653 km²** |
| Additional flooding inferred in built-up areas | 77 km² |
| Maximum flood extent, 6–19 Sep | 751 km² |
| Median estimated depth in the detected flood, 7 Sep | 0.58 m (90th percentile 1.77 m) |
| **Flooded buildings, 7 Sep** | **22,273** |
| – by depth: < 0.6 m / 0.6–1.5 m / 1.5–2.4 m / > 2.4 m | 14,652 / 6,442 / 1,016 / 163 |
| – detected by radar / inferred in built-up areas | 2,516 / 19,757 |
| **Validation, 12 Sep**: four EMS areas, optical reference acquired the same day | **IoU 0.568**, precision 0.852, recall 0.630 |

**Validation metrics:**
- **IoU** (intersection over union): the overlap between the mapped flood and the reference, divided by their combined area. A value of 1 is a perfect match.
- **Precision:** the share of mapped flood that the reference confirms.
- **Recall:** the share of the reference flood that was detected.

All values are estimates. The main sources of uncertainty are described under [Limitations](#limitations).

## Method summary

1. **Imagery.** Each flood date is paired with a pre-event Sentinel-1 image from the same relative orbit, acquired 12–24 days earlier. Images from the same orbit share the same viewing geometry, so differences between them reflect changes on the ground. Both images are calibrated and terrain-corrected in ESA SNAP to γ⁰ backscatter at 20 m resolution, then resampled onto a common grid.
2. **Flood extent.** Calm open water reflects the radar signal away from the sensor, so flooded land appears darker than before the event. Pixels are classified as flooded using the UN-SPIDER Recommended Practice change rule: post-event ÷ pre-event backscatter (dB) greater than 1.25. Four masks are then applied:
   - permanent water;
   - slopes steeper than 5°;
   - patches smaller than 0.5 ha;
   - dense settlements, where radar detections are unreliable.
3. **Flood depth.** Along the flood edge the water surface meets the ground, so terrain elevation at the edge approximates the water level. The FLEXTH tool (European Commission Joint Research Centre) derives the water level from many edge points on the FABDEM terrain model and computes depth as water level minus ground elevation. Because radar cannot detect water between buildings, FLEXTH also extends the flood into built-up areas where the terrain lies below the adjacent water level. These areas are reported separately as *inferred*.
4. **Building exposure.** Each Microsoft Global ML building footprint is sampled at its centre point and assigned to a depth band: < 0.6, 0.6–1.5, 1.5–2.4 or > 2.4 m (approximately 2, 5 and 8 ft).
5. **Validation.** Flood maps are compared with Copernicus EMS delineations derived from optical imagery acquired on the same day. Only areas that EMS analysed are scored: cloud-free parts of its area of interest that Sentinel-1 also imaged.

The complete methodology, including every parameter and the reasoning behind each decision, is given in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Results

### Flood extent over time

![Flood extent over time](outputs/figures/fig02_extent_timeseries.png)

*Figure 2. Flood extent on each Sentinel-1 date, and flooded area over time.*

- **Recession:** detected flood extent peaked at approximately 650 km² on 7 September, then fell to approximately 290 km² on 12 September and 250 km² on 18–19 September.
- **Coverage:** each date was acquired from a different relative orbit, so the imaged area varies slightly between dates.
- **Maximum flood extent (751 km²):** land detected as flooded on the peak date or on at least two dates.
- **Union of all dates (974 km²):** this is an upper bound, because it also accumulates false detections from the lower-quality dates.

### Change detection

![Before, after and change around Palamas](outputs/figures/fig03_backscatter_change_palamas.png)

*Figure 3. VV backscatter before (26 August) and after (7 September) the flood near Palamas, and the resulting decrease. Flooded fields become dark; the orange outline marks the mapped flood extent.*

### Validation against Copernicus EMS

![Agreement map, Palamas, 12 September](outputs/figures/fig04_validation_palamas_20230912.png)

*Figure 4. Agreement between the Sentinel-1 flood map and the Copernicus EMS delineation for the Palamas area, 12 September 2023.*

| Date | Reference | IoU | Precision | Recall |
|---|---|---|---|---|
| **12 Sep** | 4 EMS areas, SPOT-6/7, same day | **0.568** | 0.852 | 0.630 |
| **19 Sep** | 3 EMS areas, WorldView-2, same day | 0.422 | 0.496 | 0.739 |
| **18 Sep** | 1 EMS area, WorldView-2, same day | 0.195 | 0.270 | 0.411 |
| 7 Sep | EMS map derived from the same Sentinel-1 image | 0.720 | 0.756 | 0.938 |
| 6 Sep | EMS map derived from the same Sentinel-1 image | 0.430 | 0.600 | 0.602 |

**Independence:** only the 12, 18 and 19 September comparisons are independent. EMS derived its 6 and 7 September maps from the same Sentinel-1 acquisitions, so those rows measure agreement between two methods rather than accuracy.

**What the 12 September results show:**
- **High precision:** most areas mapped as flooded are confirmed by the reference.
- **Misses:** most missed flooding lies in fields that show no backscatter decrease at all. That is consistent with flooded standing crops, where water and stems together brighten the signal, or with saturated ground mapped as flood in the optical imagery.
- **False detections:** in three of the four areas, 58–65 % of false detections fall on ground that EMS classifies as "flood trace", i.e. recently drained.

### Comparison of flood-mapping methods

![Method comparison](outputs/figures/fig05_method_comparison.png)

*Figure 5. IoU against Copernicus EMS for each method and date. All methods except the last are reference-free: they use either a fixed published threshold or an unsupervised (automatic) threshold derived from the image itself. The last method uses a threshold calibrated against EMS, and is an upper bound on achievable accuracy.*

SAR flood mapping has no single standard method; operational services use several established approaches. The following were therefore applied to the same images and scored identically:
- UN-SPIDER change rule (VV and VH);
- Otsu thresholding of the change image;
- Otsu thresholding of the post-event image alone (VV and VH);
- the Copernicus Global Flood Monitoring (GFM) automated product;
- a threshold calibrated against EMS.

Three findings:
- **Single-image thresholding is unreliable.** Otsu thresholding of the post-event image performs well only at the flood peak, when water occupies a large share of the image. On later dates the histogram has a single dominant mode (dry land), which the threshold then splits, misclassifying large areas of dry land as water.
- **Change detection is robust.** Including a pre-event image removes most of these errors. On 12 September the fixed UN-SPIDER rule matches the calibrated threshold without using any reference data.
- **No method performs best on every date.** All methods score poorly on 18 September, when the backscatter decrease over the reference flood was weak.

### Settlements

![Settlement mask, Larissa](outputs/figures/fig06_settlement_mask_larissa.png)

*Figure 6. Flood detections in Larissa city on 12 September 2023, with and without the settlement mask.*

**Why towns produce false detections:**
- Built-up areas return strong radar backscatter, because walls and the ground act as corner reflectors, so values are close to 0 dB.
- The UN-SPIDER rule is a ratio of dB values, so small changes in such pixels produce large ratios. For example, a change from −3.4 to −5.0 dB gives a ratio of 1.47, which exceeds the threshold.

**How this is handled:** radar detections are therefore excluded in dense settlements. Flooding there is inferred from terrain during the depth step (Figure 1) and reported separately.

### Flood depth

![Depth methods compared](outputs/figures/fig07_depth_methods_palamas.png)

*Figure 7. Water depth from two terrain-based methods applied to the same flood map, alongside the Copernicus EMS depth product. Bias and correlation (r) are relative to EMS.*

**FwDET** takes the water level from the single nearest flood-edge pixel. Because SAR flood maps are fragmented, this leads it to underestimate depth here.

**FLEXTH** averages up to 200 edge pixels and fills small gaps first, and matches the EMS depth pattern more closely. The EMS product is itself a terrain-based model, so this comparison indicates consistency rather than accuracy.

### Building exposure

![Buildings by depth band](outputs/figures/fig08_buildings_by_depth_band.png)

*Figure 8. Flooded buildings by depth band on 7 and 12 September, split into buildings where flooding was detected by radar and buildings in inferred built-up flooding.*

### Acquisition timing

![Acquisition timeline](outputs/figures/fig09_acquisition_timeline.png)

*Figure 9. Sentinel-1 acquisitions and Copernicus EMS reference images. Each post-event image is paired with a pre-event image from the same orbit; independent references were acquired on the same day as the radar images.*

## Limitations

- **Urban areas and vegetation.** SAR cannot reliably detect water between buildings or beneath standing crops.
  - **Settlements:** flooding is inferred from terrain only. These inferred areas account for most flooded buildings: 19,757 of 22,273 on 7 September.
  - **Crops:** flooded crops are largely missed.
- **Depth accuracy.** Depths derive from a 30 m terrain model with roughly 1–2 m vertical error, comparable to many flood depths.
  - **Villages:** depths are underestimated. Metamorfosi was reported to be under 4–5 m of water; the estimates there are a median of 0.4 m and a maximum of 2.5 m. The EMS depth product shows the same pattern.
  - **How to use the depths:** treat them as indicative depth bands rather than precise values.
- **Acquisition timing.** Sentinel-1 revisits the area every few days, whereas flood levels change within hours. The image closest to the peak (7 September, 16:24 UTC) may post-date the maximum water level in places.
- **Reference data.**
  - Optical reference maps contain their own errors.
  - Cloud cover left 28–34 % of the Karditsa area unanalysed on 12 and 18 September.
  - Sentinel-1 imaged only part of the Stefanovikio area on 12 September.
- **Spatial resolution.** At 20 m, narrow channels, streets and individual buildings are not resolved. High-resolution, high-revisit commercial SAR addresses these limits.

## Repository structure

```
config/pipeline_config.yaml   study area, image pairs, reference products, parameters
src/pipeline/                 download, processing (SNAP), grid, change detection, methods,
                              validation, terrain, depth, FLEXTH interface, exposure
scripts/                      processing steps (see below)
tests/unit/                   unit tests (pytest)
outputs/figures/              figures shown above
docs/METHODOLOGY.md           full methodology
```

## Running the workflow

Requirements:
- Python 3.11 or later, with the packages in `requirements.txt`;
- ESA SNAP 9 or later (`gpt` available on the system);
- a Copernicus Data Space Ecosystem account, with credentials stored in `config/.env` as `CDSE_USER` and `CDSE_PASSWORD`. This file is excluded from version control.

```bash
python scripts/download_external.py     # FABDEM, building footprints, FLEXTH, Natural Earth
python scripts/check_scenes.py          # Sentinel-1 coverage check for every pass
python scripts/run_processing.py        # download and geocode all passes (several hours; SNAP)
python scripts/fetch_ems.py             # Copernicus EMS EMSR692 reference products
python scripts/download_jrc.py          # JRC Global Surface Water occurrence
python scripts/prepare_terrain.py       # slope mask on the analysis grid
python scripts/run_analysis.py          # change detection and validation per pair
python scripts/run_methods.py           # all methods, including GFM -> method_comparison.csv
python scripts/run_flexth.py 20230907 20230912 --method unspider_vv_settle --builtup-buffer-m 40
python scripts/run_exposure.py 20230907 20230912
python scripts/run_flexth.py 20230907 20230912   # depth on the unmasked map, for comparison
python scripts/compare_depth.py
python scripts/run_extent_summary.py
python scripts/make_figures.py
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
