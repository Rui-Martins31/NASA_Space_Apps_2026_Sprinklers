"""Batch 4 historical distribution metrics: HIS-01, HIS-02, HIS-05, HIS-06, HIS-09.

Pure functions over the `l1_cal_monthly` schema; the reference comes from `history_pool`
(spec/metodologia_metricas.md, 7B and 7D):
- HIS-01/02/09: FIXED reference (whole pool of [ref_start, ref_end]);
- HIS-05/06: reference without the evaluated year (leave-one-out);
- below `min_ref_years` the statistics are NA; sample standard deviation (ddof=1).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .history_pool import (
    MAX_UNKNOWN_DAYS, MIN_REF_YEARS, reference_fixed, reference_loo, valid_mask,
)

HIS01_COLUMNS = ["cell", "series", "month", "n_ref_years", "median_cell_days"]
HIS02_COLUMNS = ["cell", "series", "month", "n_ref_years", "p10", "p90"]
HIS05_COLUMNS = ["cell", "series", "year", "month", "cell_days", "valid_month",
                 "n_ref_years", "ref_mean", "ref_std", "zscore"]
HIS06_COLUMNS = ["cell", "series", "year", "month", "cell_days", "valid_month",
                 "n_ref_years", "percentile"]
HIS09_COLUMNS = ["cell", "series", "year", "n_months_evaluated", "n_months_above",
                 "months_above"]
_SORT_FIXED = ["cell", "series", "month"]
_SORT_LOO = ["cell", "series", "year", "month"]


def _finish(table: pd.DataFrame, columns, sort_cols) -> pd.DataFrame:
    """Select columns, sort by the key and reset the index."""
    return table[columns].sort_values(sort_cols).reset_index(drop=True)


def his01_hist_median(monthly: pd.DataFrame, ref_start=None, ref_end=None,
                      min_ref_years: int = MIN_REF_YEARS,
                      max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.DataFrame:
    """HIS-01: historical median of cell_days per (cell, series, month), fixed reference.
    NA if n_ref_years < min_ref_years."""
    ref = reference_fixed(monthly, ref_start, ref_end, min_ref_years, max_unknown_days)
    ref = ref.rename(columns={"ref_median": "median_cell_days"})
    return _finish(ref, HIS01_COLUMNS, _SORT_FIXED)


def his02_hist_band(monthly: pd.DataFrame, ref_start=None, ref_end=None,
                    min_ref_years: int = MIN_REF_YEARS,
                    max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.DataFrame:
    """HIS-02: historical range (linear p10, p90) per (cell, series, month), fixed reference.
    NA if n_ref_years < min_ref_years."""
    ref = reference_fixed(monthly, ref_start, ref_end, min_ref_years, max_unknown_days)
    ref = ref.rename(columns={"ref_p10": "p10", "ref_p90": "p90"})
    return _finish(ref, HIS02_COLUMNS, _SORT_FIXED)


def his05_zscore(monthly: pd.DataFrame, ref_start=None, ref_end=None,
                 min_ref_years: int = MIN_REF_YEARS,
                 max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.DataFrame:
    """HIS-05: monthly z-score (cell_days - ref_mean)/ref_std with the reference without the evaluated year.
    NA if the month is invalid, the sample is too small or ref_std == 0."""
    loo = reference_loo(monthly, ref_start, ref_end, min_ref_years, max_unknown_days)
    if loo.empty:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in HIS05_COLUMNS})
    std = loo["ref_std"].astype("float64")
    num = loo["cell_days"].astype("float64") - loo["ref_mean"].astype("float64")
    ok = loo["valid_month"].astype(bool) & std.notna() & (std != 0)
    z = (num / std.where(std != 0)).where(ok)
    out = loo.assign(zscore=z.astype("float64"))
    return _finish(out, HIS05_COLUMNS, _SORT_LOO)


def his06_percentile(monthly: pd.DataFrame, ref_start=None, ref_end=None,
                     min_ref_years: int = MIN_REF_YEARS,
                     max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.DataFrame:
    """HIS-06: historical percentile 100*(n_below + 0.5*n_equal)/n_ref_years, reference without the
    evaluated year. NA if the month is invalid or the sample is too small (n_below NA)."""
    loo = reference_loo(monthly, ref_start, ref_end, min_ref_years, max_unknown_days)
    if loo.empty:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in HIS06_COLUMNS})
    below = loo["n_below"].astype("Float64")
    equal = loo["n_equal"].astype("Float64")
    n = loo["n_ref_years"].astype("Float64")
    pct = (100.0 * (below + 0.5 * equal) / n).astype("float64")
    pct = pct.where(below.notna().to_numpy(), np.nan)
    out = loo.assign(percentile=pct.to_numpy(dtype="float64", na_value=np.nan))
    return _finish(out, HIS06_COLUMNS, _SORT_LOO)


def his09_months_above(monthly: pd.DataFrame, ref_start=None, ref_end=None,
                       min_ref_years: int = MIN_REF_YEARS,
                       max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.DataFrame:
    """HIS-09: per (cell, series, year), valid months with cell_days > p90 (STRICT).
    FIXED reference (HIS-02), even if the evaluated year is inside the window.
    n_months_evaluated = valid months with p90 defined; months_above = "3,4" (empty if none)."""
    band = his02_hist_band(monthly, ref_start, ref_end, min_ref_years, max_unknown_days)
    if monthly.empty:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in HIS09_COLUMNS})
    m = monthly[["cell", "series", "year", "month", "cell_days"]].assign(
        valid_month=valid_mask(monthly, max_unknown_days).to_numpy()).merge(
        band[["cell", "series", "month", "p90"]], on=["cell", "series", "month"], how="left")
    evaluated = m["valid_month"].astype(bool) & m["p90"].notna()
    above = evaluated & (m["cell_days"].astype("float64") > m["p90"])
    keys = ["cell", "series", "year"]
    # one group per (cell, series, year): counts by sum; "3,4" is only built for the groups with
    # some month above (join of the already sorted months), without a per-group loop over all rows
    flags = m[keys].assign(_ev=evaluated.to_numpy(), _ab=above.to_numpy())
    out = flags.groupby(keys, sort=False, observed=True).agg(
        n_months_evaluated=("_ev", "sum"), n_months_above=("_ab", "sum")).reset_index()
    hits = m.loc[above.to_numpy(), keys + ["month"]].sort_values(keys + ["month"])
    text = (hits.assign(month=hits["month"].astype("int64").astype(str)).groupby(keys, sort=False, observed=True)["month"]
            .agg(",".join).rename("months_above").reset_index())
    out = out.merge(text, on=keys, how="left")
    out["months_above"] = out["months_above"].fillna("")
    out["year"] = out["year"].astype("int64")
    out["n_months_evaluated"] = out["n_months_evaluated"].astype("int64")
    out["n_months_above"] = out["n_months_above"].astype("int64")
    return _finish(out, HIS09_COLUMNS, keys)
