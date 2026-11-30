"""Batch 5 spatial metrics over active cells: ESP-02, ESP-03 and ESP-06.

Shared input: `build_cell_year`, derived from `cell_days` (output of L1's `eligible_cell_days`,
key `cell`; `country` is no longer a key). `build_cell_year` is the PER-CELL table (sparse: only
cell-years with a detection). ESP-02/03/06 are POPULATION statistics over all the cells
received: the result is one row per (series, year) or per series, and carries a fixed
`cell = GLOBAL_CELL` (-1), like the pipeline's other global tables (that way every table shares the
key column `cell` and the backend filters `cell = -1`). The caller (the notebook) chooses the
set of cells. Per cell there is `esp06_cell_years_active`.
Pure functions over DataFrames, no I/O. Specification: spec/metodologia_metricas.md (7E, 7F).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import GLOBAL_CELL, as_series_views, require_columns

CELL_YEAR_COLUMNS = ["cell", "series", "year", "n_days"]
_CELL_YEAR_KEY = ["cell", "series", "year"]


def build_cell_year(cell_days: pd.DataFrame) -> pd.DataFrame:
    """Distinct days with a detection for each cell, per series and year (per-cell table, sparse).

    `combined` is the union by (date, cell) across sensors; satellites of the same sensor count
    once. Series with no rows do not appear. Columns: cell, series, year, n_days (int64 except series),
    sorted by (cell, series, year). Raises ValueError if columns are missing, there are missing
    values in date/cell, a negative `cell` (GLOBAL_CELL is not a cell) or an instrument other
    than MODIS/VIIRS."""
    require_columns(cell_days, ["date", "cell", "instrument"])
    for col in ("date", "cell"):
        if cell_days[col].isna().any():
            raise ValueError(f"missing values in {col!r}")
    work = pd.DataFrame({
        "date": pd.to_datetime(cell_days["date"]).dt.normalize().to_numpy(),
        "cell": cell_days["cell"].astype("int64").to_numpy(),
        "instrument": cell_days["instrument"].astype(object).to_numpy(),
    })
    if (work["cell"] < 0).any():
        raise ValueError("negative cell in cell_days (GLOBAL_CELL is not a cell)")
    parts = []
    for series, sub in as_series_views(work).items():
        days = sub.drop_duplicates(["cell", "date"])
        g = (days.assign(year=days["date"].dt.year.astype("int64"))
             .groupby(["cell", "year"], observed=True).size().rename("n_days").reset_index())
        g["series"] = series
        parts.append(g)
    out = pd.concat(parts, ignore_index=True)[CELL_YEAR_COLUMNS]
    out = out.astype({"cell": "int64", "year": "int64", "n_days": "int64"})
    return out.sort_values(_CELL_YEAR_KEY).reset_index(drop=True)


# ---------------------------------------------------------------- ESP-02, ESP-03, ESP-06
ESP02_COLUMNS = ["cell", "series", "year", "n_active_cells"]
ESP03_COLUMNS = ["cell", "series", "year", "n_active_cells", "mean_days", "median_days", "p90_days",
                 "max_days", "n_cells_1d", "n_cells_2_5d", "n_cells_6_15d", "n_cells_16plus"]
ESP06_COLUMNS = ["cell", "series", "n_years_analysed", "n_cells", "n_cells_2plus_years",
                 "pct_cells_2plus", "mean_years_per_cell", "max_years"]
ESP06_CELL_COLUMNS = ["cell", "series", "n_years_active", "n_years_valid"]
ELIGIBLE_YEARS_COLUMNS = ["series", "year"]
_ESP02_DTYPES = {"cell": "int64", "series": "object", "year": "int64", "n_active_cells": "int64"}
_ESP03_DTYPES = {"cell": "int64", "series": "object", "year": "int64", "n_active_cells": "int64",
                 "mean_days": "float64", "median_days": "float64", "p90_days": "float64", "max_days": "int64",
                 "n_cells_1d": "int64", "n_cells_2_5d": "int64", "n_cells_6_15d": "int64",
                 "n_cells_16plus": "int64"}
_ESP06_DTYPES = {"cell": "int64", "series": "object", "n_years_analysed": "int64", "n_cells": "int64",
                 "n_cells_2plus_years": "int64", "pct_cells_2plus": "float64",
                 "mean_years_per_cell": "float64", "max_years": "Int64"}
_ESP06_CELL_DTYPES = {"cell": "int64", "series": "object", "n_years_active": "int64",
                      "n_years_valid": "int64"}


def _require_no_na(df: pd.DataFrame, columns) -> None:
    for col in columns:
        if df[col].isna().any():
            raise ValueError(f"missing values in {col!r}")


def _empty(dtypes: dict) -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype=t) for c, t in dtypes.items()})


def _clean_cell_year(cell_year: pd.DataFrame) -> pd.DataFrame:
    """Validate and normalize the cell-year dtypes. ValueError if columns are missing, there are missing
    values, n_days <= 0, a negative cell or repeated (cell, series, year) keys."""
    require_columns(cell_year, CELL_YEAR_COLUMNS)
    _require_no_na(cell_year, CELL_YEAR_COLUMNS)
    work = pd.DataFrame({
        "cell": cell_year["cell"].astype("int64").to_numpy(),
        "series": cell_year["series"].astype(object).to_numpy(),
        "year": cell_year["year"].astype("int64").to_numpy(),
        "n_days": cell_year["n_days"].astype("int64").to_numpy(),
    })
    if (work["n_days"] <= 0).any():
        raise ValueError("n_days must be >= 1 in every row of cell_year")
    if (work["cell"] < 0).any():
        raise ValueError("negative cell in cell_year (GLOBAL_CELL is not a cell)")
    if work.duplicated(_CELL_YEAR_KEY).any():
        raise ValueError("duplicate (cell, series, year) keys in cell_year")
    return work


def _global_first(out: pd.DataFrame) -> pd.DataFrame:
    """Add the `cell = GLOBAL_CELL` column (first) to a population statistic."""
    out.insert(0, "cell", np.full(len(out), GLOBAL_CELL, dtype="int64"))
    return out


def esp02_active_cells(cell_year: pd.DataFrame) -> pd.DataFrame:
    """ESP-02: active cells (distinct, with n_days >= 1) per series and year, over ALL the cells
    of `cell_year`. Global row: `cell = GLOBAL_CELL`. It can be summed across disjoint slices of cells."""
    work = _clean_cell_year(cell_year)
    if work.empty:
        return _empty(_ESP02_DTYPES)
    out = (work.groupby(["series", "year"], observed=True).size()
           .rename("n_active_cells").reset_index())
    out = _global_first(out).astype(_ESP02_DTYPES)[ESP02_COLUMNS]
    return out.sort_values(["series", "year"]).reset_index(drop=True)


def esp03_recurrence(cell_year: pd.DataFrame) -> pd.DataFrame:
    """ESP-03: recurrence (days with a detection per active cell) per series and year, over ALL the cells
    of `cell_year` (`cell = GLOBAL_CELL`). Statistics of n_days over the active cells; p90 =
    linear percentile; buckets 1, 2-5, 6-15, >=16 days. The buckets and n_active_cells add up across
    disjoint slices of cells; mean, median and p90 do not (they can only be computed with all the cells together).
    The loop is per (series, year): at most 3 series x years, never per cell."""
    work = _clean_cell_year(cell_year)
    if work.empty:
        return _empty(_ESP03_DTYPES)
    rows = []
    for (series, year), vals in work.groupby(["series", "year"], observed=True)["n_days"]:
        d = vals.to_numpy()
        rows.append((GLOBAL_CELL, series, year, d.size, d.mean(), np.median(d),
                     np.percentile(d, 90, method="linear"), d.max(),
                     int((d == 1).sum()), int(((d >= 2) & (d <= 5)).sum()),
                     int(((d >= 6) & (d <= 15)).sum()), int((d >= 16).sum())))
    out = pd.DataFrame(rows, columns=ESP03_COLUMNS).astype(_ESP03_DTYPES)
    return out.sort_values(["series", "year"]).reset_index(drop=True)


def _eligible_frame(work: pd.DataFrame, eligible_years: pd.DataFrame | None) -> pd.DataFrame:
    """Valid years (series, year): the ones given (validated) or, if None, the ones present in `work`."""
    if eligible_years is None:
        return work[["series", "year"]].drop_duplicates()
    require_columns(eligible_years, ELIGIBLE_YEARS_COLUMNS)
    _require_no_na(eligible_years, ELIGIBLE_YEARS_COLUMNS)
    eligible = pd.DataFrame({
        "series": eligible_years["series"].astype(object).to_numpy(),
        "year": eligible_years["year"].astype("int64").to_numpy(),
    })
    if eligible.duplicated().any():
        raise ValueError("duplicate (series, year) keys in eligible_years")
    return eligible


def esp06_interannual(cell_year: pd.DataFrame, eligible_years: pd.DataFrame | None = None) -> pd.DataFrame:
    """ESP-06: inter-annual recurrence of the cells, per series, over ALL the cells of `cell_year`
    (`cell = GLOBAL_CELL`). `eligible_years` (series, year) = valid years (global: it does not depend on the
    cell); only those are included (None = all the ones present in cell_year). Per cell, the number of
    eligible years with a detection is counted. Series with eligible years but no cells appear with n_cells = 0
    (pct, mean and max NA); series of cell_year with no eligible year, with n_years_analysed = 0.
    ValueError on repeated keys or missing values in eligible_years."""
    work = _clean_cell_year(cell_year)
    eligible = _eligible_frame(work, eligible_years)
    gkeys = ["series"]
    groups = pd.concat([eligible[gkeys], work[gkeys]]).drop_duplicates()
    if groups.empty:
        return _empty(_ESP06_DTYPES)
    n_years = eligible.groupby(gkeys, observed=True).size().rename("n_years_analysed").reset_index()
    kept = work.merge(eligible, on=gkeys + ["year"], how="inner")
    per_cell = kept.groupby(gkeys + ["cell"], observed=True).size().rename("years").reset_index()
    per_cell["is_2plus"] = (per_cell["years"] >= 2).astype("int64")
    stats = (per_cell.groupby(gkeys, observed=True)
             .agg(n_cells=("years", "size"), n_cells_2plus_years=("is_2plus", "sum"),
                  mean_years_per_cell=("years", "mean"), max_years=("years", "max")).reset_index())
    out = groups.merge(n_years, on=gkeys, how="left").merge(stats, on=gkeys, how="left")
    for col in ("n_years_analysed", "n_cells", "n_cells_2plus_years"):
        out[col] = out[col].fillna(0).astype("int64")
    has_cells = out["n_cells"] > 0
    out["pct_cells_2plus"] = (100.0 * out["n_cells_2plus_years"] / out["n_cells"]).where(has_cells)
    out["mean_years_per_cell"] = out["mean_years_per_cell"].where(has_cells).astype("float64")
    out["max_years"] = out["max_years"].where(has_cells).astype("Int64")
    out = _global_first(out)[ESP06_COLUMNS].astype(_ESP06_DTYPES)
    return out.sort_values(gkeys).reset_index(drop=True)


def esp06_cell_years_active(cell_year: pd.DataFrame, eligible_years: pd.DataFrame | None = None) -> pd.DataFrame:
    """ESP-06 per cell: valid years with activity for each cell. SPARSE table with
    cell, series, n_years_active, n_years_valid: `n_years_active` = years of `eligible_years`
    (series, year) in which the cell has a detection (>= 1; cells with no active valid year do not
    appear) and `n_years_valid` = number of valid years of the series (the same for every cell of the series:
    the set of valid years is global). `eligible_years=None` => the years present in `cell_year`.
    Same validations as `esp06_interannual`. Sorted by (cell, series)."""
    work = _clean_cell_year(cell_year)
    eligible = _eligible_frame(work, eligible_years)
    if work.empty or eligible.empty:
        return _empty(_ESP06_CELL_DTYPES)
    n_valid = eligible.groupby("series", observed=True).size().rename("n_years_valid").reset_index()
    kept = work.merge(eligible, on=["series", "year"], how="inner")
    out = (kept.groupby(["cell", "series"], observed=True).size().rename("n_years_active").reset_index()
           .merge(n_valid, on="series", how="left"))
    out = out[ESP06_CELL_COLUMNS].astype(_ESP06_CELL_DTYPES)
    return out.sort_values(["cell", "series"]).reset_index(drop=True)
