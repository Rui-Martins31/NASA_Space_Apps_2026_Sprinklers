# Data

The data is **not** in Git. It lives in a shared Google Drive folder:

```
Sprinklers/                       <- owner: pedrolobao200207, shared with the team
├── raw/
│   ├── MODIS_All_Countries/      modis_<year>_all_countries.zip        (2000-2025, ~30-90 MB each)
│   ├── VIIRS NOAA-20/            viirs-jpss1_<year>_all_countries.zip  (2018-2025)
│   └── VIIRS SNPP/               viirs-snpp_<year>_all_countries.zip  (2012+, subject to inventory)
├── processed/                    harmonized Parquet, one per sensor and year (generated on Colab)
└── metrics/                      one Parquet folder per metric, per cell (generated on Colab, read by the backend)
```

## Format of the zips in `raw/`
Each zip has one CSV per country: `modis/2000/modis_2000_<Country>.csv` (countries with underscores, e.g. `Cote_d_Ivoire`).
MODIS columns (15): `latitude, longitude, brightness, scan, track, acq_date, acq_time, satellite, instrument,
confidence, version, bright_t31, frp, daynight, type`. VIIRS uses `bright_ti4`/`bright_ti5` and `l/n/h` confidence
(see the `firms-active-fire-attributes` skill). Verified sample: `modis_2000` = 163 countries, 261,363 rows.

Keep the sources separate. NOAA-20 files use `viirs-jpss1` and satellite code
`N20`. Suomi NPP files use `viirs-snpp` and satellite code `N`. Duplicate
archives with the same sensor/year are resolved by notebook 01's existing
discovery rules.

Notebook 02 defaults to MODIS and NOAA-20. Its source selection also controls
cached partials, daily consolidation, coverage and logs. S-NPP is processed
separately by notebook 09 for HAR-12. A source/year subset publishes only
that subset; use a separate validation output folder for pilot runs.

## Per-cell metrics (new)
The metrics are **no longer grouped by country**. Each detection is assigned to a **cell** of a regular grid
(`GRID_DEG`, 0.01° by default in the notebooks, ~1 km; the library uses 0.1° if no grid is passed). The
key is `cell` (int64 = `ilat * n_lon + ilon`, see `data/pipeline/metrics/common.py`). Global rows (which
used to be `country = "ALL"`) have `cell = -1`.

Each per-cell table is **a Parquet folder** in `metrics/<name>/` and has the columns
`cell, ilat, ilon, lat, lon, lat_band` (cell center; `lat_band` = 10° latitude band), sorted by
`(ilat, ilon)` and partitioned by `series` and/or `lat_band`. That way the backend answers `(lat, lon, radius)` by reading only
the bands the circle touches, with DuckDB (serverless, free). Tested reference example:

```bash
python data/pipeline/scripts/query_area.py data/metrics l1_cal_monthly 38.72 -9.14 20 combined
```

Sparse tables: only cells with activity. Outside them, the value is 0 **within the series' coverage range**
(`l1_meta_month_validity` / `l1_meta_year_validity` say which months/years are partial or have days of unknown
coverage). `_runs` records each run (grid, commit, parameters, rows per table) and is written
**last**: a run that stops halfway is not recorded.

Tables and columns: `MANIFEST.md`.

## Flow
1. On Colab, `data/pipeline/notebooks/01_ingest_harmonize.ipynb` reads the zips from `raw/`, harmonizes them and saves `processed/<sensor>_<year>.parquet` (`country` column included, no longer used by the metrics). It skips what already exists.
2. Notebooks `02` … `09` read `processed/` (or the tables already computed) and save to `metrics/`. The code comes from the repo (`data/pipeline/metrics/`) via `git clone` on Colab. Order: `02` → `03`, `04`, `05`, `06`, `07` → `08` (`09` is independent and feeds `08`).
   - **Before the first full run**, set `RUN_DIAGNOSTIC = True` in notebook 02 (a single year): it prints the number of cells, the rows per table and the estimated Parquet size for all years, compared with `DISK_BUDGET_GB`. If it does not fit, adjust `STATS_GRID_DEG` (statistics grid, e.g. 0.1°), `MIN_ACTIVE_YEARS` and `SERIES_PUBLISHED` in the parameters at the top of the notebook, without touching the code.
   - Methodology and batches: `spec/metodologia_metricas.md`.
   - Tests: `cd data/pipeline && python -m pytest tests -q` (needs `pandas`, `numpy`, `pyarrow`, `duckdb`, `pytest`).
3. Publish the final tables to the backend's disk (or to a folder synced with a bucket):

```bash
pip install -r requirements.txt
python data/pipeline/scripts/publish_metrics.py /content/drive/MyDrive/Sprinklers/metrics data/metrics
```

`data/metrics/` is ignored by Git. Only the final tables are copied (`_partial_*`, `_l2_parts`, `*.tmp` are skipped).
For a free bucket (Cloudflare R2 or Backblaze B2, 10 GB; check the egress terms), sync that
folder with `rclone sync data/metrics <remote>:<bucket>`. The old `scripts/fetch_data.py` (gdown of the `metrics/` folder) is
no longer the recommended path: the tables are large, partitioned folders.

## Access
- Colab: the `Sprinklers` folder belongs to another account. In Drive, *Organize → Add shortcut* in *My Drive*, so that the path `/content/drive/MyDrive/Sprinklers` works.
- Backend: only needs the published final tables (local disk or bucket); it does not read the Drive.

See `MANIFEST.md` for what each file contains.
