# Batch 5 report

Metrics: **ESP-02, ESP-03, ESP-06, QA-05, ADD-05, ADD-06** (plus the shared `build_cell_year` base).
Methodology: `spec/metodologia_metricas.md` (sections 7E and 7F). Status: implemented and tested locally; **not yet run on Colab with real data**. ESP-01 and ESP-04 are postponed (the per-country area/mask is missing).

## Files
| Type | File |
|---|---|
| Code | `data/pipeline/metrics/cell_recurrence.py` (`build_cell_year`, ESP-02/03/06), `filter_sensitivity.py` (ADD-05), `coverage_steps.py` (QA-05, ADD-06) |
| Tests | `data/pipeline/tests/test_cell_recurrence.py` (73), `test_filter_sensitivity.py` (40), `test_coverage_steps.py` (44), `test_notebook_lote5.py` (8); helpers `helpers_lote5.py` |
| Notebook | `data/pipeline/notebooks/06_metrics_lote5.ipynb` |
| Tool (shared, `[TOOLS]`) | `data/pipeline/scripts/mutate.py`: mutation harness that first runs the unmutated copy |
| Shared files updated | `data/MANIFEST.md` (`l5_*` tables), `spec/metodologia_metricas.md` (L5 status, reserved files) |

## How to run
- Tests: `cd data/pipeline && python -m pytest tests -q`. The notebook tests need a Parquet engine (`pyarrow`); without it they are skipped.
- Notebook: `06_metrics_lote5.ipynb` on Colab, after running notebooks 01 and 02. For a short test: `SENSORS = {'modis'}`, `YEARS = {2000}`. In partial runs only the (series, year) pairs actually computed go into ESP-06; a year's `combined` series only exists if **all** of that year's files have been processed.
- Mutation: `python data/pipeline/scripts/mutate.py MUTANTS.json --tests tests/test_x.py` (format in the script header).

## Decisions and interpretations
1. **`combined` = union by (country, date, cell) across sensors**; satellites of the same sensor count once.
2. **ESP-06:** `eligible_years` are the valid years of `l1_cal_annual`. Groups with valid years but no cells appear with `n_cells = 0` and `pct_cells_2plus`, `mean_years_per_cell` and `max_years` NA (`max_years` is `Int64`). An empty `eligible_years` (≠ `None`) means "no valid year". The notebook also includes the countries with no eligible cell at all.
3. **ADD-05:** variants `{"types", "include_na_type"}`; confidence is always `n`/`h`; invalid dates and coordinates are ignored (as in L1); an NA country or instrument becomes `"unknown"`; satellites of the same sensor count together. A group appears with all 3 variants if it passes at least one.
4. **QA-05:** sums `n_rows_global` over repeated (instrument, date) rows and normalizes the date, like ADD-02; **it is a global proxy**, not real per-region coverage. `pct_confirmed + pct_zero_days = 100`.
5. **ADD-06:** requires the month to be valid in the `modis` and `combined` series; `ALL` row with `n_months` = distinct months. Repeated keys or NA in `l1_cal_monthly` ⇒ `ValueError`.
6. **Private copies** of `valid_mask` and `require_no_na` in the modules (rule 7E: do not import code from L2–L4).

## Verification done
- **Tests:** 165 L5 tests. Full suite: **519 pass and 3 are skipped on pandas 3.1.1 and on pandas 2.2.3** (throwaway venvs with `pyarrow` and `scipy`).
- **Mutations** (`mutate.py` harness, baseline checked first): 34 mutants of `cell_recurrence.py`, 36 of `filter_sensitivity.py`, 37 of `coverage_steps.py`; **107/107 detected by an assertion**. In the notebook, 16/18: one equivalent mutant (the `computed` assertion is a redundant guard, the series filter already guarantees it) and one that crashes with a runtime error instead of failing on an assertion (resume disabled, fails loudly).
- **Independent cross-check** (pure Python, synthetic world of 8 years × 5 countries, 11,055 rows): ESP-02/03 (mean, median, linear p90, buckets), ESP-06 with and without eligible years, ADD-05 (3 variants, 195 rows), QA-05 (324 rows, plus the complement to 100 of ADD-02) and ADD-06 (including `ALL`); and the cell-year against L1's CAL-04 (105 comparisons). 0 differences, on both pandas versions.
- **Notebook** run locally with a simulated Drive (`l1_*` tables computed with the L1 code): literal values computed by hand, resume, a partial deleted and redone, a grid change (and changing back), `max_unknown_days`, partial runs, empty selection, a year with no eligible cells and a missing `l1_*` table (clear message).
- **Independent review** by a fresh-context agent (it received the code and the specification, not the summary); each finding was reproduced before acting.

## Independent review
It found no divergence from the specification and no errors in the six metrics (its own oracles with 200–300 cases each, pandas 2.2 and 3.1, `category`/`string`, 35 mutants all killed). The problems were in the notebook:

| # | Finding | Verification | What was done |
|---|---|---|---|
| 1 | With partial `SENSORS`/`YEARS`, ESP-06 used the valid years of the whole `l1_cal_annual`: `PT/modis` came out with 2 years analyzed and 0% recurrence when only one year had been processed | Confirmed | Only fully computed (series, year) pairs are included; test with `YEARS={2018}` |
| 2 | The notebook's check failed on legitimate partial runs (after saving), and a year's `combined` could come out with MODIS only | Confirmed | `combined` only exists if all of the year's files have been processed; the check uses the same criterion; tests with MODIS only and VIIRS only |
| 3 | Countries with valid years and no eligible cell disappeared from ESP-06 | Confirmed | The per-block loop includes the countries in `eligible_years`; test with country `ZZ` |
| 4 | A year with no eligible cells saved an empty Parquet with a `null` column that broke reading with filters | Read in the code; the case was not reproduced separately | An empty `cell_year` is not saved; test with a year of low confidence only |
| 5 | Selecting `viirs` instead of `viirs-jpss1` gave `No objects to concatenate` | Confirmed | `ValueError` that lists the available files; test |
| – | Empty-output dtypes of `build_cell_year`/ADD-05 (`object` vs `string`), reading without `category`, log without the years actually covered | Minor | Covered in 4; the log now records `series_years_computed`. Text dtypes are not fixed by the specification |

## Limitations and next steps
- **Not run with real data.** Only MODIS 2000 and synthetic worlds exist. Memory for real VIIRS not measured: ESP-06 consolidates in blocks of countries (`ESP06_BLOCK`), but it is worth enabling High-RAM.
- The notebook runs `git clone` of `main`, which will only have the L5 code after the pull request.
- QA-05 does not distinguish a data gap from a real absence of fire.
- The `combined` series has the artificial 2018 step; for the full history use `modis`.
- SHA-256 of the `metrics/` files to be recorded in `MANIFEST.md` after the Colab run.
