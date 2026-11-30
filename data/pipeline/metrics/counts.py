"""Batch 1 count metrics: OBS-01, OBS-02, OBS-03, QA-02, QA-03, QA-04.

Pure functions: DataFrame in the processed/ schema -> "tidy" table sorted by the keys.
Conventions in spec/metodologia_metricas.md (eligible, grid, division by zero => NA).
The geographic unit is the cell (`cell`, int64 = `common.cell_key(lat, lon, grid_deg)`), not the country.
Rows with an invalid acq_date (see count_invalid_dates) or invalid coordinates (see
count_invalid_coords) are left out of ALL tables: the sum of OBS-01 equals the number of
rows minus those with an invalid date or coordinates. A detection that appears in files of
different countries in the same cell is counted once per row, but the cell-days of QA-03/QA-04
do not depend on the country (the same cell-day coming from two countries counts 1).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import (GRID_DEG, cell_key, eligible, parse_dates, require_columns,
                     valid_coords)

KEY_MONTH = ["cell", "year", "month", "instrument", "satellite"]
KEY_SAT = ["cell", "year", "instrument", "satellite"]
KEY_INST = ["cell", "year", "instrument"]


def _xy(df: pd.DataFrame):
    """(latitude, longitude) as float64 (NA/text => NaN), without failing on nullable dtypes."""
    lat = pd.to_numeric(df["latitude"], errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
    lon = pd.to_numeric(df["longitude"], errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
    return lat, lon


def _prepare(df: pd.DataFrame, columns, with_eligible: bool = False,
             grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """Subset of the requested columns, with valid year/month/date and `cell` (int64).
    Rows with an invalid date or invalid coordinates are removed (latitude/longitude
    no longer exist in the result: they only remain as `cell`). `eligible` (bool) only if with_eligible."""
    columns = list(dict.fromkeys(list(columns) + ["latitude", "longitude"]))
    require_columns(df, columns + (["type", "confidence_class"] if with_eligible else []))
    work = df[columns].copy()
    if with_eligible:
        work["eligible"] = eligible(df).to_numpy()
    date = parse_dates(work["acq_date"]).reset_index(drop=True)
    lat, lon = _xy(work)
    ok = date.notna().to_numpy() & valid_coords(lat, lon)
    work = work[ok].reset_index(drop=True)
    date = date[ok].reset_index(drop=True)
    work["cell"] = cell_key(lat[ok], lon[ok], grid_deg).astype("int64")
    work = work.drop(columns=["latitude", "longitude"])
    work["date"] = date
    work["year"] = date.dt.year.astype("int64")
    work["month"] = date.dt.month.astype("int64")
    for k in ("instrument", "satellite"):
        if k in work:
            work[k] = work[k].astype("string").fillna("unknown")
    return work


def count_invalid_dates(df: pd.DataFrame) -> int:
    """Rows whose acq_date is not a real YYYY-MM-DD date (left out of the metrics)."""
    require_columns(df, ["acq_date"])
    return int(parse_dates(df["acq_date"]).isna().sum())


def count_invalid_coords(df: pd.DataFrame) -> int:
    """Rows with non-finite or out-of-range coordinates (left out of all the metrics)."""
    require_columns(df, ["latitude", "longitude"])
    return int((~valid_coords(*_xy(df))).sum())


def _pct(num: pd.Series, den: pd.Series) -> pd.Series:
    """100 * num / den; NA where den == 0 (never 0 or inf)."""
    return 100.0 * num / den.where(den != 0)


def _size(frame: pd.DataFrame, keys, name: str) -> pd.DataFrame:
    out = frame.groupby(keys, sort=True, observed=True).size().rename(name).reset_index()
    out[name] = out[name].astype("int64")
    return out


def _sorted(frame: pd.DataFrame, keys) -> pd.DataFrame:
    return frame.sort_values(keys).reset_index(drop=True)


# --------------------------------------------------------------------------- OBS
def obs01_raw_counts(df: pd.DataFrame, grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """OBS-01: raw detections (before the filter) per cell, year, month, instrument and satellite."""
    work = _prepare(df, ["instrument", "satellite", "acq_date"], grid_deg=grid_deg)
    return _sorted(_size(work, KEY_MONTH, "n_raw"), KEY_MONTH)


def obs03_filtered_counts(df: pd.DataFrame, grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """OBS-03: eligible detections, with the same groups as OBS-01 (0 where nothing passes the filter)."""
    work = _prepare(df, ["instrument", "satellite", "acq_date"], with_eligible=True, grid_deg=grid_deg)
    raw = _size(work, KEY_MONTH, "n_raw").drop(columns="n_raw")
    elig = _size(work[work["eligible"]], KEY_MONTH, "n_eligible")
    out = raw.merge(elig, on=KEY_MONTH, how="left")
    out["n_eligible"] = out["n_eligible"].fillna(0).astype("int64")
    return _sorted(out, KEY_MONTH)


def qa02_retention(df: pd.DataFrame, grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """QA-02: filter retention rate = n_eligible / n_raw (in %), per OBS-01 group."""
    work = _prepare(df, ["instrument", "satellite", "acq_date"], with_eligible=True, grid_deg=grid_deg)
    raw = _size(work, KEY_MONTH, "n_raw")
    elig = _size(work[work["eligible"]], KEY_MONTH, "n_eligible")
    out = raw.merge(elig, on=KEY_MONTH, how="left")
    out["n_eligible"] = out["n_eligible"].fillna(0).astype("int64")
    out["pct_retained"] = _pct(out["n_eligible"], out["n_raw"])
    return _sorted(out, KEY_MONTH)


def obs02_confidence_dist(df: pd.DataFrame, grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """OBS-02: distribution by confidence class (all rows, before the filter).
    Missing class => 'unknown'. `pct` sums to 100 per (cell, year, instrument)."""
    require_columns(df, ["confidence_class"])
    work = _prepare(df, ["instrument", "acq_date", "confidence_class"], grid_deg=grid_deg)
    work["confidence_class"] = work["confidence_class"].astype("string").fillna("unknown")
    keys = KEY_INST + ["confidence_class"]
    out = _size(work, keys, "n")
    total = out.groupby(KEY_INST, observed=True)["n"].transform("sum")
    out["pct"] = _pct(out["n"], total)
    return _sorted(out, keys)


# ---------------------------------------------------------------------------- QA
def _eligible_cell_days(df: pd.DataFrame, grid_deg: float):
    """(eligible rows with a valid date and coordinates, with `cell`), and the table of those
    rows deduplicated by (cell, year, instrument, satellite, day)."""
    work = _prepare(df, ["instrument", "satellite", "acq_date"], with_eligible=True, grid_deg=grid_deg)
    work = work[work["eligible"]].reset_index(drop=True)
    dedup = work.drop_duplicates(KEY_SAT + ["date"])
    return work, dedup


def qa03_cellday_grouped(df: pd.DataFrame, grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """QA-03: per satellite, how many eligible points repeat a cell-day already observed
    by the same satellite. n_grouped = n_eligible - n_cell_days (distinct cell-day pairs).
    n_eligible only counts eligible rows with a valid date and coordinates."""
    work, dedup = _eligible_cell_days(df, grid_deg)
    n_elig = _size(work, KEY_SAT, "n_eligible")
    n_cd = _size(dedup, KEY_SAT, "n_cell_days")
    out = n_elig.merge(n_cd, on=KEY_SAT, how="left")
    out["n_grouped"] = (out["n_eligible"] - out["n_cell_days"]).astype("int64")
    return _sorted(out, KEY_SAT)


def qa04_redundancy(df: pd.DataFrame, grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """QA-04: redundancy between satellites of the same sensor = sum of the unique cell-days
    of each satellite minus the union (never mixes MODIS with VIIRS)."""
    _, dedup = _eligible_cell_days(df, grid_deg)
    total = _size(dedup, KEY_INST, "sum_cell_days_by_satellite")
    union = _size(dedup.drop_duplicates(KEY_INST + ["date"]), KEY_INST, "n_cell_days_union")
    out = total.merge(union, on=KEY_INST, how="left")
    out["n_redundant"] = (out["sum_cell_days_by_satellite"] - out["n_cell_days_union"]).astype("int64")
    return _sorted(out, KEY_INST)
