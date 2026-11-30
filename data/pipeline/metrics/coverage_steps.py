"""Batch 5 metrics on coverage and the step of the `combined` series: QA-05 and ADD-06.

QA-05: days with confirmed global coverage (proxy), the complement of Batch 4's ADD-02.
ADD-06: effect of the MODIS -> union (MODIS + VIIRS) step from 2018 on.

Pure functions over the `l1_cal_coverage` and `l1_cal_monthly` tables, no I/O. Imports only from
`metrics.common`; `valid_mask` and `require_no_na` are private copies (spec 7B/7E).
"""
from __future__ import annotations

import pandas as pd

from .common import GLOBAL_CELL, require_columns

QA05_COLUMNS = ["instrument", "year", "month", "n_days_expected", "n_days_confirmed",
                "pct_confirmed", "scope"]
ADD06_COLUMNS = ["cell", "year", "n_months", "sum_modis", "sum_combined",
                 "ratio_combined_modis", "excess_pct"]
QA05_SCOPE = "global_proxy"

_MONTHLY_COLUMNS = ["cell", "year", "month", "series", "cell_days", "partial", "n_unknown_days"]
_MONTH_KEY = ["cell", "year", "month"]


def valid_mask(table: pd.DataFrame, max_unknown_days: int = 0) -> pd.Series:
    """Valid month or year: not partial and with at most `max_unknown_days` days of unknown coverage."""
    return (~table["partial"].astype(bool)) & (table["n_unknown_days"] <= max_unknown_days)


def require_no_na(table: pd.DataFrame, columns) -> None:
    """Clear ValueError if any of the columns has missing values."""
    bad = [c for c in columns if table[c].isna().any()]
    if bad:
        raise ValueError(f"missing values in {bad}")


def qa05_confirmed_days(coverage: pd.DataFrame) -> pd.DataFrame:
    """QA-05: days with confirmed global coverage per instrument and month (global proxy).
    `n_days_expected` = the sensor's calendar days in that month (the months at the ends may be partial);
    `n_days_confirmed` = days with n_rows_global > 0; `pct_confirmed` = 100 * confirmed / expected.
    Sums n_rows_global over repeated (instrument, date) rows before counting. `scope` = "global_proxy":
    a day with no global records does not distinguish a data gap from a real absence of fire."""
    require_columns(coverage, ["instrument", "date", "n_rows_global"])
    require_no_na(coverage, ["instrument", "date", "n_rows_global"])
    work = pd.DataFrame({
        "instrument": coverage["instrument"].astype(object).to_numpy(),
        "date": pd.to_datetime(coverage["date"]).dt.normalize().to_numpy(),   # one day = one date (no time)
        "n_rows_global": coverage["n_rows_global"].astype("int64").to_numpy(),
    })
    days = work.groupby(["instrument", "date"], observed=True)["n_rows_global"].sum().reset_index()
    days["year"] = days["date"].dt.year.astype("int64")
    days["month"] = days["date"].dt.month.astype("int64")
    days["is_confirmed"] = (days["n_rows_global"] > 0).astype("int64")
    out = (days.groupby(["instrument", "year", "month"], observed=True)
           .agg(n_days_expected=("date", "size"), n_days_confirmed=("is_confirmed", "sum")).reset_index())
    out["n_days_expected"] = out["n_days_expected"].astype("int64")
    out["n_days_confirmed"] = out["n_days_confirmed"].astype("int64")
    out["pct_confirmed"] = (100.0 * out["n_days_confirmed"] / out["n_days_expected"]).astype("float64")
    out["scope"] = QA05_SCOPE
    out = out[QA05_COLUMNS]
    return out.sort_values(["instrument", "year", "month"]).reset_index(drop=True)


def add06_union_step(monthly: pd.DataFrame, max_unknown_days: int = 0) -> pd.DataFrame:
    """ADD-06: step of the `combined` series relative to `modis` per cell and year (dense `l1_cal_monthly`, with
    `cell`; output of `densify_monthly`). Only the (cell, year, month) months where the `modis` and
    `combined` series are both valid (`valid_mask`) count; the `viirs` series is ignored. `ratio_combined_modis` =
    sum_combined / sum_modis (NA if sum_modis = 0); `excess_pct` = 100 * (ratio - 1). Extra
    `cell = GLOBAL_CELL` row per year (replaces the old `ALL`): sum of the cells received, with `n_months` =
    distinct months in which some cell contributes; the global row's ratio comes from the sums. The global
    row only covers the cells given (disjoint slices add up sum_*, but not n_months). Columns: cell,
    year, n_months, sum_modis, sum_combined, ratio_combined_modis, excess_pct.
    Repeated (cell, series, year, month) keys => ValueError."""
    require_columns(monthly, _MONTHLY_COLUMNS)
    require_no_na(monthly, _MONTHLY_COLUMNS)
    work = pd.DataFrame({
        "cell": monthly["cell"].astype("int64").to_numpy(),
        "year": monthly["year"].astype("int64").to_numpy(),
        "month": monthly["month"].astype("int64").to_numpy(),
        "series": monthly["series"].astype(object).to_numpy(),
        "cell_days": monthly["cell_days"].astype("int64").to_numpy(),
        "partial": monthly["partial"].astype(bool).to_numpy(),
        "n_unknown_days": monthly["n_unknown_days"].astype("int64").to_numpy(),
    })
    if (work["cell"] < 0).any():
        raise ValueError("negative cell in l1_cal_monthly (GLOBAL_CELL is not a cell)")
    if work.duplicated(["cell", "series", "year", "month"]).any():
        raise ValueError("repeated (cell, series, year, month) keys in l1_cal_monthly")
    valid = work[valid_mask(work, max_unknown_days)]
    modis = (valid[valid["series"] == "modis"][_MONTH_KEY + ["cell_days"]]
             .rename(columns={"cell_days": "sum_modis"}))
    combined = (valid[valid["series"] == "combined"][_MONTH_KEY + ["cell_days"]]
                .rename(columns={"cell_days": "sum_combined"}))
    both = modis.merge(combined, on=_MONTH_KEY, how="inner")           # months valid in both series
    per_cell = (both.groupby(["cell", "year"], observed=True)
                .agg(n_months=("month", "size"), sum_modis=("sum_modis", "sum"),
                     sum_combined=("sum_combined", "sum")).reset_index())
    total = (both.groupby("year", observed=True)
             .agg(n_months=("month", "nunique"), sum_modis=("sum_modis", "sum"),
                  sum_combined=("sum_combined", "sum")).reset_index())
    total["cell"] = GLOBAL_CELL
    out = pd.concat([per_cell, total[per_cell.columns]], ignore_index=True)
    for col in ("cell", "year", "n_months", "sum_modis", "sum_combined"):
        out[col] = out[col].astype("int64")
    ratio = out["sum_combined"] / out["sum_modis"].where(out["sum_modis"] != 0)   # sum_modis = 0 => NA
    out["ratio_combined_modis"] = ratio.astype("float64")
    out["excess_pct"] = (100.0 * (ratio - 1.0)).astype("float64")
    out = out[ADD06_COLUMNS]
    return out.sort_values(["cell", "year"]).reset_index(drop=True)
