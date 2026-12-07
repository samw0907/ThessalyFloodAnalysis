# QGIS reproduction

The key steps of the workflow were reproduced manually in QGIS, including a Graphical Modeler model of the flood-mapping step. This folder holds the resulting layers, the QGIS project and the model, so the manual results can be inspected and compared with the scripted pipeline.

## Contents

| Folder / file | Content |
|---|---|
| `thessaly_unspider.qgz` | QGIS project (layer styling and the poster print layout) |
| `unspider_flood.model3` | Graphical Modeler model: warp → smooth (circular mean, 40 m radius) → ratio and masks → sieve (0.5 ha) → restore no-data |
| `03_unspider/` | 12 Sep flood map built step by step (`raw` → `masked` → `sieved` → `final`), and the 6, 7, 18 and 19 Sep maps from a batch run of the model |
| `04_masks/` | Permanent water, slope, settlement and building-cell masks |
| `05_validation/` | EMS reference flood and scoring area per area of interest, and per-pixel agreement classes for 12 Sep (1 = both flood, 2 = false alarm, 3 = miss, 4 = both dry) |
| `06_outputs/` | 12 Sep flood polygons and maximum-extent polygons |
| `07_flexth/` | FLEXTH inputs, the FLEXTH script (paths set relative to its folder), water depth and flood origin (1 = radar-detected, 2 = inferred in built-up areas) for 7 Sep |
| `08_exposure/` | Flooded buildings (points and footprints) with depth, depth band and source, and the counts by band |
| `09_timeseries/` | Flood maps per date on a common grid, the number of dates flooded, the maximum extent and the union |
| `10_poster/` | Scripts and images for the poster's charts, tables and legend |

All rasters are on the analysis grid (EPSG:32634, 20 m). They are stored with lossless compression; values are identical to the QGIS outputs.

**Not included,** because they are large and can be regenerated (see the main README): the Sentinel-1 backscatter images and their aligned and smoothed versions, the FABDEM terrain model and hillshade, the full building-footprint set, the JRC surface-water layer and the original EMS products. When the project is opened, QGIS reports these layers as unavailable; choose to keep them, and the remaining layers load normally. Basemaps are online tile services.

## Agreement with the scripted pipeline

| Measure | QGIS | Pipeline |
|---|---|---|
| Flooded area, 12 Sep | 30,336 ha | 30,213 ha |
| Pooled validation, 12 Sep (IoU / precision / recall) | 0.560 / 0.836 / 0.629 | 0.561 / 0.837 / 0.629 |
| Maximum flood extent | 75,882 ha | 75,738 ha |
| Flooded buildings, 7 Sep | 22,845 | 22,897 |

The QGIS flood maps contain every pipeline flood pixel. The small surpluses (0.2–0.6 %) lie at the edge of the radar swath, where GDAL's sieve treats patches touching no-data differently. The masks match the pipeline cell for cell. The building difference (52 of 22,897) comes from shallow inferred buildings at the edge of the FLEXTH expansion and from the swath edge; the two deeper depth bands match exactly.

## Licences

- Derived from Copernicus Sentinel data (2023).
- Validation layers derived from Copernicus EMS EMSR692, © European Union.
- Depth and flood-origin layers are derived from FABDEM v1-2 (Hawker et al., 2022) and are shared under **CC BY-NC-SA 4.0**.
- Building layers are derived from Microsoft Global ML Building Footprints and are shared under **ODbL**.
- `07_flexth/FLEXTH.py`: FLEXTH, European Commission JRC, EUPL 1.2; only the input and output folder lines differ from the original.
