# Batch 4 report

Metrics: **HIS-01, HIS-02, HIS-05, HIS-06, HIS-07, HIS-08, HIS-09, HIS-10, ADD-01, ADD-02**.
Methodology: `spec/metodologia_metricas.md` (sections 7B and 7D). Status: implemented and tested locally; **not yet run on Colab with the real `l1_*` tables**, which only exist after running the `02_metrics_lote1` notebook with the full data.

## Files
| Type | File |
|---|---|
| Code | `data/pipeline/metrics/history_pool.py` (shared reference pool), `history_distribution.py` (HIS-01/02/05/06/09), `history_cumulative.py` (HIS-07/08/10), `coverage_meta.py` (ADD-01/02) |
| Tests | `data/pipeline/tests/test_history_pool.py` (21), `test_history_distribution.py` (55), `test_history_cumulative.py` (30), `test_coverage_meta.py` (18); helpers `helpers_lote4.py`, `helpers_lote4_b.py` |
| Notebook | `data/pipeline/notebooks/05_metrics_lote4.ipynb` |
| Shared files updated | `data/MANIFEST.md` (`l2_*` and `l4_*` tables), `spec/metodologia_metricas.md` (L4 status, reserved files) |

## How to run
- Tests: `cd data/pipeline && python -m pytest tests -q`. The test that uses `scipy.stats.theilslopes` as the trend oracle only runs if `scipy` is installed; Colab has it.
- Notebook: open `05_metrics_lote4.ipynb` on Colab after running `02_metrics_lote1`. There is no per-year loop; it takes about 40 s to 1 min with a world of the expected size (170 countries × 3 series × 25 years, about 150 thousand monthly rows), almost all of it in HIS-05 and HIS-06.

## Decisions and interpretations
1. **`reference_fixed` and `reference_loo`** instead of a single function with a flag: the fixed reference and the one that excludes the evaluated year return tables of different shapes (per month or per row).
2. **Invalid rows** (partial or with unknown days) stay in the table. They keep `n_ref_years`, `ref_mean` and `ref_std` (they describe the pool), but `zscore`, `percentile`, `n_below` and `n_equal` are NA.
3. **HIS-05** returns NA (never infinity) when `ref_std == 0`.
4. **HIS-07:** `ytd_cell_days` is only NA if a month between January and the evaluated month is missing; `comparable` also requires all of them to be valid. `ref_start`/`ref_end` only limit the pool, not the evaluated rows.
5. **HIS-09** uses a fixed reference even if the evaluated year is in the reference window, and a strict `>` against p90. A year with no evaluable months keeps its row (0, 0, "").
6. **HIS-10:** `slope_p025` and `slope_p975` are percentiles of the slopes of all pairs of years. They are a **spread**, not a formal confidence interval. With fewer than 8 valid years the row exists with NA estimates.
7. **ADD-01** sums `n_raw` per satellite across all countries before deciding whether it is active. **ADD-02** sums duplicate `(instrument, date)` rows and counts the days present in the table (it does not refill gaps).

## Verification done
- **Tests:** 124 L4 tests (21 in the pool, 55, 30 and 18 in the three modules). Full suite (L1+L2+L4): 280 pass on pandas 3.1 (with `scipy`) and 279 on pandas 2.2 (the `scipy` test is skipped because it is not installed).
- **Mutations:** 108 mutants (pool 16, distribution 37, cumulative 24, coverage 17, review guards 14); all detected on both pandas versions, with one expected exception: the mutant that removes `observed=True` is only observable on pandas 2.2 (where it is detected), because on pandas 3 that is already the default behavior. I ran everything with a harness that first checks that the unmutated copy passes. During the work there were equivalent mutants and others that failed with a runtime error rather than on an assertion; they were replaced.
- **Independent cross-check** (written separately, in pure Python, without reusing the tested code) on a synthetic world of 3 countries × 2 series × 25 years (1,338 monthly rows): HIS-01, 02, 05, 06, 07, 08, 09, 10 (including the comparison with `scipy.stats.theilslopes`), ADD-01 and ADD-02, with and without a reference window: **0 differences**.
- **Notebook** run locally (simulated Drive): with the real `l1_*` tables from the trial run (71,394 monthly rows, few years, hence many NA statistics) and with a world of 125,970 monthly rows (about 41 s after the fixes). The final cell's invariants pass, and it fails with a clear `FileNotFoundError` if any `l1_*` table is missing.
- **Independent review** by a fresh-context agent, which received the code and the specification but not my summary. The findings and what was done with each are in the next section.

## Independent review
Done by a fresh-context agent, which received the code and the specification (sections 7B, 7D and 9) but not my summary. I reproduced each finding before acting. It found no specification violations for well-formed inputs and no tautological tests.

| # | Finding | Verification | What was done |
|---|---|---|---|
| 1 | The notebook said "recomputes everything in seconds"; HIS-05, 06 and 09 took 15 + 15 + 24 s on a world of 153 thousand rows | Confirmed | Text corrected ("about 1 minute"). HIS-09 no longer calls `reference_loo` (it only needed `valid_mask` and the fixed band): 58 s → 41 s in the notebook |
| 2 | HIS-07 and HIS-08 dropped rows with a repeated key, contradicting "one row per input row"; HIS-05/06 counted the year twice in the pool | Confirmed | `require_unique` in `reference_fixed`, `reference_loo`, HIS-07, HIS-08 and HIS-10: `ValueError` with a clear message |
| 3 | HIS-10: `n_years` counted rows, not distinct years; with a single repeated year it gave `IndexError` | Confirmed | Covered by the same uniqueness guard |
| 4 | `cell_days` with missing values crashed with an obscure `TypeError` (HIS-07/08) or a different `ValueError` (ADD-01/02) | Confirmed | `require_no_na` with a message that names the column |
| 5 | ADD-02 counted dates with a time as different days: 3 days instead of 2 | Confirmed (silent error) | `dt.normalize()` before grouping; test with timestamps on the same day |
| 6 | HIS-10: the specification said "NA if `n_years < 8`" but the code only sets the four estimates to NA | Specification ambiguity | Specification clarified: `n_years`, `first_year` and `last_year` stay filled in |
| 7 | HIS-05 leaves `ref_mean`/`ref_std` filled in on invalid rows, and 7B said the derived columns are NA | Specification ambiguity | 7B clarified: the columns derived from the observed value are NA; the ones that describe the pool stay filled in |
| 8 | `FutureWarning` warnings (`observed=False`) on pandas 2.2 with `category` keys | Confirmed, minor | `observed=True` in the `groupby` calls; a test that turns the warnings into errors |
| – | `assert` in the notebook disappears with `python -O` | Confirmed, minor | Replaced with `FileNotFoundError` |

When the uniqueness guard was added to HIS-09 it turned out to be dead code (`reference_fixed` already applies it first) and it was removed.

**Note for L3 (teammate):** points 6 and 7 clarify the specification after batch 3 was handed to the teammate. 7B now says that `ref_mean` and `n_ref_years` stay filled in on the invalid rows of HIS-03; if L3 set them to NA, the cross-test after the merge will show the difference.

## Limitations and next steps
- **Not run with real data.** Only MODIS 2000 and derived files exist; the historical statistics were validated with synthetic worlds. The real result comes from Colab.
- With `MAX_UNKNOWN_DAYS = 0`, any day of unknown coverage invalidates the month. If the real MODIS has many isolated gaps, the reference loses years; it is a notebook parameter.
- The `combined` series has the artificial 2018 step; for the full history, trends and anomalies should use `modis`.
- **Cross-test with L3**, after the merge: the HIS-03 `ref_mean` (L3) must match the `reference_loo` `ref_mean` (L4) for the same inputs. The two implementations are independent.
- SHA-256 of the `metrics/` files to be recorded in `MANIFEST.md` after the Colab run.
