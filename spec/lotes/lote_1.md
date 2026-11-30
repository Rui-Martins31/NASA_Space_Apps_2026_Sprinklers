# Batch 1 report

Metrics: **OBS-01, OBS-02, OBS-03, QA-02, QA-03, QA-04, CAL-01, CAL-02, CAL-03, CAL-04**.
Methodology: `spec/metodologia_metricas.md`. Status: implemented and tested locally; **not yet run on Colab with the full data**.

## Files
| Type | File |
|---|---|
| Code | `data/pipeline/metrics/common.py`, `counts.py`, `calendar_metrics.py` (+ empty `__init__.py`) |
| Tests | `data/pipeline/tests/test_common.py` (24), `test_counts.py` (33), `test_calendar_metrics.py` (19), `test_integration_sample_lote1.py` (3), helper `helpers_lote1.py` |
| Notebook | `data/pipeline/notebooks/02_metrics_lote1.ipynb` (replaces the `02_metrics.ipynb` skeleton, which was removed) |
| Shared files updated | `requirements.txt` (+`pytest`), `data/README.md`, `data/MANIFEST.md`, `spec/metodologia_metricas.md` (L1 status and section 8) |

## How to run
- Tests: `cd data/pipeline && python -m pytest tests -q` (79 tests; 3 are integration tests and only run with `SPRINKLERS_SAMPLE_PARQUET=<path to modis_2000.parquet>`).
- Notebook: open it on Colab, run cell 1 (mounts the Drive and runs `git clone` of the repo), and for a short test set `SENSORS = {'modis'}` and `YEARS = {2000}` in cell 2. The results go to `Sprinklers/metrics/l1_*.parquet`.

## Decisions and deviations from the methodology document
1. **Unknown coverage:** the document planned an `unknown_coverage` column in `l1_cal_daily`. Since the daily table only has days with activity, a day with no detection at all would have no row. Instead there is now `l1_cal_coverage` (the full calendar of each sensor, `n_rows_global == 0` ⇒ unknown) and `n_unknown_days` in the monthly and annual tables. Section 8 of the document was updated.
2. **Dense monthly and annual tables:** months with no activity appear with `cell_days = 0`, only within the `[first, last]` range of each series (`viirs` has no rows before 2018).
3. **`combined`** always exists, even when there is only MODIS; at that point it equals `modis`.
4. **Invalid coordinates** (NaN, out of range): left out of the per-cell metrics (QA-03/04 and CAL) but counted in OBS-01/02/03 and QA-02. **Invalid dates** are left out of all of them. Both counts go to `_log_lote1.csv`.
5. **Consistency guards:** `cal_monthly` raises `ValueError` if there is activity outside the coverage range, and the notebook fails if there are repeated keys across files (it indicates rows with a date outside the file's year).
6. `QA-02` with `n_raw == 0` does not occur (the groups come from the raw rows); the division-by-zero guard (`_pct`) is tested separately.

## Verification done
- **79 green tests** on pandas 3.1 and on pandas 2.2.3 (Colab usually has 2.x).
- **27 deliberate mutations** of the code (naive grid, removing the eligibility filter, counting rows instead of cell-days, `combined` without the union, `<=`→`<` at the month boundary, division by zero, invalid dates, etc.): **all detected**, on both pandas versions. A first round let 3 survive (`1/0` division, invalid dates and upper/lower case in `global_day_counts`); tests were added and they now die.
- **Notebook run locally** on a simulated "Drive" with the real `modis_2000` sample and two derived files (`modis_2018`, `viirs-jpss1_2018`, deliberately overlapping): the consolidated tables are **identical** to the ones computed directly on all the data; `l1_cal_daily` matches a pure-Python oracle (14,071 keys); the 2018 `combined` series (25,170) falls between the larger sensor and the sum (16,994 + 17,665); the second run skips what was already done.
- **Real `modis_2000` sample:** filter retention 93.1% (243,432 of 261,363); confidence h 78,044, n 172,450, l 10,869; 126,649 cell-days for 243,432 detections; coverage 2000-11-01 to 2000-12-31 with no missing days; QA-04 = 0 (Terra only).

## Limitations and risks
- **Not run on Colab with real VIIRS.** VIIRS is about 3 GB compressed; each file is read with 8 columns, but the functions make several passes and the text `acq_date` is heavy. If memory runs out: *High-RAM*, or process by year (`YEARS`).
- **Coverage** is a proxy: a day with no global detection at all for a sensor is treated as unknown, but it does not distinguish a data gap from a real absence of fire.
- The **`combined`** series mixes sensors and has an artificial step in 2018; for the full history, use `modis`.
- `QA-04` for VIIRS is always 0 (there is only NOAA-20).
- SHA-256 of the `metrics/` files to be recorded in `MANIFEST.md` after the Colab run.
