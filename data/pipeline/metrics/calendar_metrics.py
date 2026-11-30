"""Batch 1 calendar metrics per cell: CAL-01/02 (daily), CAL-03 (monthly), CAL-04 (annual).

Unit: cell-day (distinct cell x UTC day pair) over eligible detections. `cell` is the int64 from
`common.cell_key(lat, lon, grid_deg)`; the country is no longer a key.
Series: `modis`, `viirs` and `combined` (union of cell-days; a cell-day detected by both
sensors counts 1). Before 2018 only MODIS exists, so `combined` has an artificial
step in 2018: see spec/metodologia_metricas.md.

The per-cell tables are SPARSE (only cell-months/years with activity). The part that is the same for
every cell (each series' range, `partial`, `n_unknown_days`) lives in small tables
(`month_validity`, `year_validity`). `densify_monthly`/`densify_annual` join the two and
fill with 0 the months with no activity WITHIN the series' range, only for the requested cells
(never for the whole world), reproducing the old dense schema (`country` -> `cell`).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import GRID_DEG, coarsen_cell, parse_dates, require_columns
from .counts import _eligible_cell_days

SERIES = ("modis", "viirs", "combined")
INSTRUMENTS = ("MODIS", "VIIRS")
DAILY_COLUMNS = ["cell", "date", "in_modis", "in_viirs"]
CELL_DAYS_COLUMNS = ["date", "cell", "instrument", "satellite"]
MONTH_VALIDITY_COLUMNS = ["series", "year", "month", "partial", "n_unknown_days"]
YEAR_VALIDITY_COLUMNS = ["series", "year", "partial", "n_unknown_days"]
SPARSE_MONTHLY_COLUMNS = ["cell", "year", "month", "series", "cell_days"]
SPARSE_ANNUAL_COLUMNS = ["cell", "year", "series", "cell_days"]
MONTHLY_COLUMNS = ["cell", "year", "month", "series", "cell_days", "partial", "n_unknown_days"]
ANNUAL_COLUMNS = ["cell", "year", "series", "cell_days", "partial", "n_unknown_days"]
_DTYPES = {"cell": "int64", "year": "int64", "month": "int64", "cell_days": "int64",
           "n_unknown_days": "int64", "partial": "bool", "in_modis": "bool", "in_viirs": "bool",
           "series": "object", "date": "datetime64[ns]"}


def _empty(columns) -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype=_DTYPES[c]) for c in columns})


def _upper_instrument(frame: pd.DataFrame) -> np.ndarray:
    """Upper-case instrument (object array); raises ValueError if there is one other than
    MODIS/VIIRS or a missing one."""
    inst = frame["instrument"].astype("string").str.upper()
    unknown = sorted(set(inst.dropna().unique()) - set(INSTRUMENTS))
    if unknown or inst.isna().any():
        raise ValueError(f"unknown or missing instrument: {unknown}")
    return inst.to_numpy(dtype=object)


def eligible_cell_days(df: pd.DataFrame, grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """Distinct eligible cell-days per satellite: date, cell, instrument, satellite
    (deduplicated on the 4 columns and sorted). Requires latitude/longitude; rows with invalid
    coordinates or dates are left out. Compact table the notebook saves per file (it does not keep
    the whole of VIIRS in memory)."""
    _, dedup = _eligible_cell_days(df, grid_deg)
    return dedup[CELL_DAYS_COLUMNS].sort_values(CELL_DAYS_COLUMNS).reset_index(drop=True)


def cal_daily(cell_days: pd.DataFrame) -> pd.DataFrame:
    """CAL-01/CAL-02 per cell: one row per cell-day with activity and the flags `in_modis` and
    `in_viirs` (bool). The `combined` series is `in_modis | in_viirs`. Sparse; sorted by (cell, date).
    Raises ValueError if there is an instrument other than MODIS/VIIRS."""
    require_columns(cell_days, ["cell", "date", "instrument"])
    if len(cell_days) == 0:
        return _empty(DAILY_COLUMNS)
    inst = _upper_instrument(cell_days)
    frame = pd.DataFrame({"cell": cell_days["cell"].to_numpy(dtype="int64"),
                          "date": cell_days["date"].to_numpy(),
                          "in_modis": inst == "MODIS", "in_viirs": inst == "VIIRS"})
    out = frame.groupby(["cell", "date"], sort=True)[["in_modis", "in_viirs"]].max().reset_index()
    return out.astype({"in_modis": "bool", "in_viirs": "bool"})[DAILY_COLUMNS]


def global_day_counts(df: pd.DataFrame) -> pd.DataFrame:
    """Detections (all rows with a valid date) per instrument and day, at the global level.
    Per file; the notebook concatenates the years before calling cal_coverage."""
    require_columns(df, ["instrument", "acq_date"])
    work = pd.DataFrame({"instrument": df["instrument"].astype("string").str.upper().to_numpy(),
                         "date": parse_dates(df["acq_date"]).to_numpy()})
    work = work[work["date"].notna()]
    out = (work.groupby(["instrument", "date"], observed=True).size()
           .rename("n_rows_global").reset_index())
    out["n_rows_global"] = out["n_rows_global"].astype("int64")
    return out.sort_values(["instrument", "date"]).reset_index(drop=True)


def cal_coverage(day_counts: pd.DataFrame) -> pd.DataFrame:
    """Full calendar from the [first, last] date of each sensor, with 0 on days with
    no global detection (=> unknown coverage). Sums repeated days (several files)."""
    require_columns(day_counts, ["instrument", "date", "n_rows_global"])
    parts = []
    for inst, g in day_counts.groupby("instrument", observed=True):
        s = g.groupby("date")["n_rows_global"].sum()
        full = s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="D"), fill_value=0)
        parts.append(pd.DataFrame({"instrument": inst, "date": full.index,
                                   "n_rows_global": full.to_numpy().astype("int64")}))
    if not parts:
        return pd.DataFrame({"instrument": pd.Series(dtype="string"),
                             "date": pd.Series(dtype="datetime64[ns]"),
                             "n_rows_global": pd.Series(dtype="int64")})
    return pd.concat(parts, ignore_index=True).sort_values(["instrument", "date"]).reset_index(drop=True)


def _series_ranges(coverage: pd.DataFrame) -> dict:
    """series -> (first date, last date, dates with no global detection). `combined` covers from
    the smallest first to the largest last; a day is unknown if the sum of the sensors is 0."""
    unknown_inst = sorted(set(coverage["instrument"]) - set(INSTRUMENTS))
    if unknown_inst:
        raise ValueError(f"unknown instrument in the coverage: {unknown_inst}")
    out = {}
    for inst in INSTRUMENTS:
        g = coverage[coverage["instrument"] == inst]
        if len(g):
            out[inst.lower()] = (g["date"].min(), g["date"].max(),
                                 pd.DatetimeIndex(g.loc[g["n_rows_global"] == 0, "date"]))
    first, last = coverage["date"].min(), coverage["date"].max()
    total = coverage.groupby("date")["n_rows_global"].sum().reindex(
        pd.date_range(first, last, freq="D"), fill_value=0)
    out["combined"] = (first, last, pd.DatetimeIndex(total.index[total.to_numpy() == 0]))
    return out


def month_validity(coverage: pd.DataFrame) -> pd.DataFrame:
    """Validity of each month of each series (the same for every cell): DENSE within the range
    [first, last] of the series. `partial`: the month is not fully inside the range.
    `n_unknown_days`: days of the month with no global detection (unknown coverage). Empty coverage =>
    empty table. Raises ValueError if the coverage has an instrument other than MODIS/VIIRS."""
    require_columns(coverage, ["instrument", "date", "n_rows_global"])
    if len(coverage) == 0:
        return _empty(MONTH_VALIDITY_COLUMNS)
    parts = []
    for series, (first, last, unknown) in _series_ranges(coverage).items():
        frame = pd.DataFrame({"period": pd.period_range(first, last, freq="M")})
        unk = pd.Series(unknown.to_period("M")).value_counts()
        frame["n_unknown_days"] = frame["period"].map(unk).fillna(0).astype("int64")
        starts = frame["period"].map(lambda p: p.start_time)
        ends = frame["period"].map(lambda p: p.end_time.normalize())
        frame["partial"] = ~((starts >= first) & (ends <= last))
        frame["year"] = frame["period"].map(lambda p: p.year).astype("int64")
        frame["month"] = frame["period"].map(lambda p: p.month).astype("int64")
        frame["series"] = series
        parts.append(frame[MONTH_VALIDITY_COLUMNS])
    out = pd.concat(parts, ignore_index=True)
    return out.sort_values(["series", "year", "month"]).reset_index(drop=True)


def year_validity(validity: pd.DataFrame) -> pd.DataFrame:
    """Annual validity of each series from `month_validity`: `partial` if a month of the
    year is missing (outside the series' range) or if a month is partial; `n_unknown_days` sums the months."""
    require_columns(validity, MONTH_VALIDITY_COLUMNS)
    if len(validity) == 0:
        return _empty(YEAR_VALIDITY_COLUMNS)
    g = validity.groupby(["series", "year"], observed=True)
    out = g.agg(n_months=("month", "count"), any_partial=("partial", "any"),
                n_unknown_days=("n_unknown_days", "sum")).reset_index()
    out["partial"] = (out["any_partial"] | (out["n_months"] < 12)).astype("bool")
    out["n_unknown_days"] = out["n_unknown_days"].astype("int64")
    out["year"] = out["year"].astype("int64")
    return out[YEAR_VALIDITY_COLUMNS].sort_values(["series", "year"]).reset_index(drop=True)


def cal_monthly(cell_days: pd.DataFrame, coverage: pd.DataFrame) -> pd.DataFrame:
    """CAL-03 per cell, SPARSE: cell-days per (cell, year, month, series), only where `cell_days > 0`.
    `combined` is the union of the distinct cell-days of both sensors (not the sum). `coverage` is only
    used to validate: raises ValueError if there is activity outside the series' coverage range
    (or for a series with no coverage) or an instrument other than MODIS/VIIRS. `partial` and
    `n_unknown_days` come from `month_validity`; join with `densify_monthly`.
    Independent across years: it can be computed one year at a time."""
    require_columns(cell_days, ["cell", "date", "instrument"])
    require_columns(coverage, ["instrument", "date", "n_rows_global"])
    if len(coverage) == 0:
        if len(cell_days):
            raise ValueError("there is daily activity but the coverage is empty")
        return _empty(SPARSE_MONTHLY_COLUMNS)
    ranges = _series_ranges(coverage)
    inst = _upper_instrument(cell_days) if len(cell_days) else np.array([], dtype=object)
    cells = cell_days["cell"].to_numpy(dtype="int64")
    dates = cell_days["date"].to_numpy()
    parts = []
    for series in SERIES:
        mask = np.ones(len(cells), dtype=bool) if series == "combined" else inst == series.upper()
        sub = pd.DataFrame({"cell": cells[mask], "date": dates[mask]}).drop_duplicates()
        if len(sub) == 0:
            continue
        if series not in ranges:
            raise ValueError(f"daily activity outside the coverage range of series '{series}'")
        first, last, _ = ranges[series]
        if sub["date"].min() < first or sub["date"].max() > last:
            raise ValueError(f"daily activity outside the coverage range of series '{series}'")
        grouped = (sub.groupby(["cell", sub["date"].dt.year.rename("year"),
                                sub["date"].dt.month.rename("month")], sort=True)
                   .size().rename("cell_days").reset_index())
        grouped["series"] = series
        parts.append(grouped[SPARSE_MONTHLY_COLUMNS])
    if not parts:
        return _empty(SPARSE_MONTHLY_COLUMNS)
    out = pd.concat(parts, ignore_index=True).astype(
        {c: "int64" for c in ("cell", "year", "month", "cell_days")})
    return out.sort_values(["cell", "year", "month", "series"]).reset_index(drop=True)


def cal_annual(monthly: pd.DataFrame) -> pd.DataFrame:
    """CAL-04 per cell, SPARSE: sum of the months per (cell, year, series), only `cell_days > 0`.
    `partial`/`n_unknown_days` come from `year_validity`; join with `densify_annual`."""
    require_columns(monthly, ["cell", "year", "series", "cell_days"])
    if len(monthly) == 0:
        return _empty(SPARSE_ANNUAL_COLUMNS)
    out = (monthly.groupby(["cell", "year", "series"], sort=True, observed=True)["cell_days"]
           .sum().reset_index())
    out = out[out["cell_days"] > 0].astype({"cell": "int64", "year": "int64", "cell_days": "int64"})
    return out[SPARSE_ANNUAL_COLUMNS].sort_values(["cell", "year", "series"]).reset_index(drop=True)


def _densify(sparse: pd.DataFrame, validity: pd.DataFrame, cells, keys, columns, label) -> pd.DataFrame:
    if cells is None:
        cells = np.sort(sparse["cell"].unique().astype("int64"))
    else:
        cells = np.unique(np.asarray(cells, dtype="int64"))
    if len(validity) == 0:
        if len(sparse):
            raise ValueError(f"there is {label} activity but the validity table is empty")
        return _empty(columns)
    sparse = sparse[sparse["cell"].isin(cells)]
    frame = pd.DataFrame({"cell": np.repeat(cells, len(validity))})
    for col in validity.columns:
        frame[col] = np.tile(validity[col].to_numpy(), len(cells))
    out = frame.merge(sparse[["cell"] + keys + ["cell_days"]], on=["cell"] + keys, how="left")
    out["cell_days"] = out["cell_days"].fillna(0).astype("int64")
    if int(out["cell_days"].sum()) != int(sparse["cell_days"].sum()):
        raise ValueError(f"{label} activity outside the periods of the validity table")
    out = out[columns].astype({"cell": "int64", "cell_days": "int64", "year": "int64"})
    order = ["cell"] + [c for c in ("year", "month", "series") if c in columns]
    return out.sort_values(order, kind="mergesort").reset_index(drop=True)


def densify_monthly(monthly: pd.DataFrame, validity: pd.DataFrame, cells=None) -> pd.DataFrame:
    """DENSE monthly table (old `l1_cal_monthly` schema, with `cell` in place of `country`):
    for each cell in `cells` (by default the ones present in `monthly`) and each (series, year, month) of
    `validity`, `cell_days` (0 if there is no row in `monthly`), `partial` and `n_unknown_days`.
    Only generates rows for the requested cells: call it on slices of cells, never for the whole world.
    Raises ValueError if `monthly` has activity in a month that `validity` does not have."""
    require_columns(monthly, SPARSE_MONTHLY_COLUMNS)
    require_columns(validity, MONTH_VALIDITY_COLUMNS)
    return _densify(monthly, validity[MONTH_VALIDITY_COLUMNS], cells,
                    ["year", "month", "series"], MONTHLY_COLUMNS, "monthly")


def densify_annual(annual: pd.DataFrame, validity: pd.DataFrame, cells=None) -> pd.DataFrame:
    """DENSE annual table (old `l1_cal_annual` schema, with `cell`): `cell_days` (0 with no row),
    `partial` and `n_unknown_days` from `year_validity`, for the cells in `cells` (see densify_monthly)."""
    require_columns(annual, SPARSE_ANNUAL_COLUMNS)
    require_columns(validity, YEAR_VALIDITY_COLUMNS)
    return _densify(annual, validity[YEAR_VALIDITY_COLUMNS], cells,
                    ["year", "series"], ANNUAL_COLUMNS, "annual")


def active_cells(monthly: pd.DataFrame, validity: pd.DataFrame, min_years: int,
                 max_unknown_days: int = 0) -> np.ndarray:
    """Cells (int64, sorted) with activity (`cell_days > 0`, in any series) in at least
    `min_years` DISTINCT years, counting only valid months (not partial and with at most
    `max_unknown_days` unknown days: the same rule as the statistics' `valid_mask`).
    Used to prune the cells that would never have enough historical reference."""
    require_columns(monthly, SPARSE_MONTHLY_COLUMNS)
    require_columns(validity, MONTH_VALIDITY_COLUMNS)
    ok = validity[(~validity["partial"].astype(bool)) & (validity["n_unknown_days"] <= max_unknown_days)]
    active = monthly[monthly["cell_days"] > 0].merge(
        ok[["series", "year", "month"]], on=["series", "year", "month"], how="inner")
    years = active.drop_duplicates(["cell", "year"]).groupby("cell").size()
    return np.sort(years.index[years >= min_years].to_numpy(dtype="int64"))


def coarsen_cell_days(cell_days: pd.DataFrame, grid_deg: float, to_deg: float) -> pd.DataFrame:
    """Reduce the resolution of an `eligible_cell_days` table: each `grid_deg` cell becomes the
    `to_deg` cell that contains it (`common.coarsen_cell`) and the repeated rows (same coarse cell, day,
    instrument and satellite) are deduplicated. `to_deg` must be a multiple of `grid_deg`."""
    require_columns(cell_days, CELL_DAYS_COLUMNS)
    out = cell_days[CELL_DAYS_COLUMNS].copy()
    out["cell"] = coarsen_cell(out["cell"].to_numpy(dtype="int64"), grid_deg, to_deg).astype("int64")
    return out.drop_duplicates().sort_values(CELL_DAYS_COLUMNS).reset_index(drop=True)
