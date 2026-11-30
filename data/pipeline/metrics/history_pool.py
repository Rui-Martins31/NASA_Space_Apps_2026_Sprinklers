"""Historical reference pool shared by the Batch 4 metrics (HIS-01/02/05/06/07/09).

Pure functions over the `l1_cal_monthly` schema (key `cell`, int64). Rules in
spec/metodologia_metricas.md, 7B:
- valid month = not partial and with at most MAX_UNKNOWN_DAYS days of unknown coverage;
- pool of (cell, series, month) = `cell_days` values of the valid months of that calendar month,
  one per year, within [ref_start, ref_end] (inclusive);
- fixed reference: whole pool; leave-one-out: pool without the evaluated year;
- below `min_ref_years` the statistics are NA (n_ref_years reports it);
- sample standard deviation (ddof=1); percentiles by linear interpolation.

Performance: there are no Python loops per (cell, series, month). Each pool becomes a row of a
matrix (groups x years) with a presence mask, and the statistics are computed per row with numpy
(the same operations as the original calculation, row by row); leave-one-out just removes the
evaluated year from the mask. The matrix has one column per year of the range (~26), so the cost is
O(rows x years); the work is done in blocks to limit memory.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import require_columns

MAX_UNKNOWN_DAYS = 0
MIN_REF_YEARS = 5

KEYS = ["cell", "series", "month"]
REQUIRED = ["cell", "series", "year", "month", "cell_days", "partial", "n_unknown_days"]
FIXED_COLUMNS = ["cell", "series", "month", "n_ref_years", "ref_mean", "ref_std",
                 "ref_median", "ref_p10", "ref_p90"]
LOO_COLUMNS = ["cell", "series", "year", "month", "cell_days", "valid_month",
               "n_ref_years", "ref_mean", "ref_std", "n_below", "n_equal"]

_BLOCK_ELEMENTS = 4_000_000          # elements (rows x years) per block in the leave-one-out


def valid_mask(table: pd.DataFrame, max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.Series:
    """Valid month (or year): not partial and with at most `max_unknown_days` unknown days."""
    ok = (table["n_unknown_days"] <= max_unknown_days).fillna(False).astype(bool)
    return (~table["partial"].astype(bool)) & ok


def require_unique(table: pd.DataFrame, keys) -> None:
    """ValueError if there are repeated keys: the l1_* tables have one row per key, and a
    repetition would be silently dropped (HIS-07/08) or counted twice in the pool."""
    dup = table.duplicated(list(keys), keep=False)
    if dup.any():
        raise ValueError(f"{int(dup.sum())} rows with a repeated key in {list(keys)}; "
                         "the input must have one row per key")


def require_no_na(table: pd.DataFrame, columns) -> None:
    """Clear ValueError if any of the columns has missing values."""
    bad = [c for c in columns if table[c].isna().any()]
    if bad:
        raise ValueError(f"missing values in {bad}")


def _in_pool(monthly: pd.DataFrame, ref_start, ref_end, max_unknown_days) -> np.ndarray:
    """Mask of the rows that go into the pool: valid and within [ref_start, ref_end]."""
    ok = valid_mask(monthly, max_unknown_days).to_numpy().copy()
    if ref_start is not None:
        ok &= (monthly["year"] >= ref_start).to_numpy()
    if ref_end is not None:
        ok &= (monthly["year"] <= ref_end).to_numpy()
    return ok


def _group_ids(table: pd.DataFrame):
    """(gid per row, number of groups) for the (cell, series, month) keys; gid = -1 if the key is NA."""
    gid = table.groupby(KEYS, sort=False, observed=True).ngroup().to_numpy()
    return gid, (int(gid.max()) + 1 if len(gid) else 0)


def _pool_matrix(gid: np.ndarray, n_groups: int, year: np.ndarray, value: np.ndarray):
    """Matrix (groups x years) with the pool values, a presence mask and the year of column 0.
    `gid`, `year` and `value` only for the pool rows (unique keys: one cell per (group, year))."""
    if len(gid) == 0:
        return np.zeros((n_groups, 1)), np.zeros((n_groups, 1), dtype=bool), 0
    ymin = int(year.min())
    width = int(year.max()) - ymin + 1
    vals = np.zeros((n_groups, width))
    present = np.zeros((n_groups, width), dtype=bool)
    col = (year - ymin).astype("int64")
    vals[gid, col] = value
    present[gid, col] = True
    return vals, present, ymin


def _lerp_percentile(sorted_vals: np.ndarray, n: np.ndarray, q: float) -> np.ndarray:
    """Percentile `q` (0-100, linear interpolation) of each row of `sorted_vals` (ascending,
    only the first `n` columns count, n >= 1). Replicates `np.percentile(..., method="linear")`."""
    rows = np.arange(len(n))
    virtual = (n - 1) * (q / 100.0)
    prev = np.floor(virtual).astype("int64")
    nxt = np.minimum(prev + 1, n - 1)
    gamma = virtual - prev
    a = sorted_vals[rows, prev]
    b = sorted_vals[rows, nxt]
    diff = b - a
    return np.where(gamma >= 0.5, b - diff * (1 - gamma), a + diff * gamma)


def reference_fixed(monthly: pd.DataFrame, ref_start=None, ref_end=None,
                    min_ref_years: int = MIN_REF_YEARS,
                    max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.DataFrame:
    """FIXED reference per (cell, series, month), always the 12 months of each existing pair.
    Columns: cell, series, month, n_ref_years, ref_mean, ref_std (ddof=1), ref_median,
    ref_p10, ref_p90. Statistics NA if n_ref_years < min_ref_years."""
    require_columns(monthly, REQUIRED)
    require_unique(monthly, ["cell", "series", "year", "month"])
    pairs = monthly[["cell", "series"]].drop_duplicates().sort_values(["cell", "series"])
    skeleton = pairs.loc[pairs.index.repeat(12)].reset_index(drop=True)
    skeleton["month"] = np.tile(np.arange(1, 13, dtype="int64"), len(pairs))
    pool = monthly[_in_pool(monthly, ref_start, ref_end, max_unknown_days)]
    gid, n_groups = _group_ids(pool)
    keep = gid >= 0
    pool, gid = pool[keep], gid[keep]
    vals, present, _ = _pool_matrix(gid, n_groups, pool["year"].to_numpy(),
                                    pool["cell_days"].to_numpy(dtype="float64"))
    n = present.sum(axis=1)
    ok = n >= max(min_ref_years, 1)
    safe_n = np.where(n > 0, n, 1)
    mean = vals.sum(axis=1) / safe_n
    ss = (present * (vals - mean[:, None]) ** 2).sum(axis=1)
    std = np.where(n > 1, np.sqrt(ss / np.where(n > 1, n - 1, 1)), np.nan)
    ordered = np.sort(np.where(present, vals, np.inf), axis=1)       # pool first, empty slots (inf) at the end
    n1 = np.maximum(n, 1)
    rows = np.arange(len(n))
    median = (ordered[rows, (n1 - 1) // 2] + ordered[rows, n1 // 2]) / 2.0
    _, first = np.unique(gid, return_index=True)                     # first row of each gid (0..G-1, in order)
    stats = pool[KEYS].iloc[first].reset_index(drop=True)
    stats["n_ref_years"] = n
    stats["ref_mean"] = np.where(ok, mean, np.nan)
    stats["ref_std"] = np.where(ok, std, np.nan)
    stats["ref_median"] = np.where(ok, median, np.nan)
    stats["ref_p10"] = np.where(ok, _lerp_percentile(ordered, n1, 10), np.nan)
    stats["ref_p90"] = np.where(ok, _lerp_percentile(ordered, n1, 90), np.nan)
    out = skeleton.merge(stats, on=KEYS, how="left")
    out["n_ref_years"] = out["n_ref_years"].fillna(0).astype("int64")
    out["month"] = out["month"].astype("int64")
    for column in ("ref_mean", "ref_std", "ref_median", "ref_p10", "ref_p90"):
        out[column] = out[column].astype("float64")
    return out[FIXED_COLUMNS].reset_index(drop=True)


def reference_loo(monthly: pd.DataFrame, ref_start=None, ref_end=None,
                  min_ref_years: int = MIN_REF_YEARS,
                  max_unknown_days: int = MAX_UNKNOWN_DAYS) -> pd.DataFrame:
    """Reference WITHOUT THE EVALUATED YEAR (leave-one-out): one row per input row.
    Columns: cell, series, year, month, cell_days, valid_month, n_ref_years, ref_mean,
    ref_std (ddof=1), n_below, n_equal (pool values below / equal to cell_days).
    ref_* and n_ref_years describe the pool and also exist for invalid rows;
    n_below/n_equal only exist for valid rows. Everything NA if n_ref_years < min_ref_years."""
    require_columns(monthly, REQUIRED)
    require_unique(monthly, ["cell", "series", "year", "month"])
    m = monthly[REQUIRED].copy()
    valid = valid_mask(m, max_unknown_days).to_numpy()
    m["valid_month"] = valid
    gid, n_groups = _group_ids(m)
    m, gid, valid = m[gid >= 0], gid[gid >= 0], valid[gid >= 0]
    if len(m) == 0:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in LOO_COLUMNS})
    in_pool = _in_pool(m, ref_start, ref_end, max_unknown_days)
    year = m["year"].to_numpy()
    x = m["cell_days"].to_numpy(dtype="float64")
    vals, present, ymin = _pool_matrix(gid[in_pool], n_groups, year[in_pool], x[in_pool])
    width = vals.shape[1]
    col = np.where(in_pool, year - ymin, 0).astype("int64")          # column of the evaluated year in the pool
    need = max(min_ref_years, 1)
    total = len(m)
    n_out = np.zeros(total, dtype="int64")
    mean_out = np.full(total, np.nan)
    std_out = np.full(total, np.nan)
    below_out = np.zeros(total, dtype="int64")
    equal_out = np.zeros(total, dtype="int64")
    block = max(1, _BLOCK_ELEMENTS // width)
    for start in range(0, total, block):
        sl = slice(start, min(start + block, total))
        v, pr = vals[gid[sl]], present[gid[sl]]                      # copies: (block x years)
        own = in_pool[sl]
        pr[np.flatnonzero(own), col[sl][own]] = False                # removes the evaluated year from the pool
        n = pr.sum(axis=1)
        safe_n = np.where(n > 0, n, 1)
        mean = (pr * v).sum(axis=1) / safe_n
        ss = (pr * (v - mean[:, None]) ** 2).sum(axis=1)
        std = np.where(n > 1, np.sqrt(ss / np.where(n > 1, n - 1, 1)), np.nan)
        xs = x[sl][:, None]
        n_out[sl], mean_out[sl], std_out[sl] = n, mean, std
        below_out[sl] = (pr & (v < xs)).sum(axis=1)
        equal_out[sl] = (pr & (v == xs)).sum(axis=1)
    ok = n_out >= need
    pos_ok = ok & valid
    out = m[["cell", "series", "year", "month", "cell_days", "valid_month"]].copy()
    out["n_ref_years"] = n_out
    out["ref_mean"] = np.where(ok, mean_out, np.nan)
    out["ref_std"] = np.where(ok, std_out, np.nan)
    for name, counts in (("n_below", below_out), ("n_equal", equal_out)):
        out[name] = pd.arrays.IntegerArray(np.where(pos_ok, counts, 0), ~pos_ok)
    out["valid_month"] = out["valid_month"].astype(bool)
    return out[LOO_COLUMNS].sort_values(["cell", "series", "year", "month"]).reset_index(drop=True)
