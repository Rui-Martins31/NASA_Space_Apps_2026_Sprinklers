"""Batch 5 test helpers: build synthetic DataFrames in the schemas used by L5.

No conftest.py. Schemas: see spec/metodologia_metricas.md (7B, 7E, 7F).
"""
import datetime as dt

import pandas as pd

# ---- cell_days (output of eligible_cell_days): date, cell, instrument, satellite (no country)
CELL_DAYS_COLUMNS = ["date", "cell", "instrument", "satellite"]


def cell_days_df(rows):
    """rows: ('YYYY-MM-DD', cell, instrument, satellite) -> DataFrame with datetime64 date and int64 cell."""
    df = pd.DataFrame(rows, columns=CELL_DAYS_COLUMNS)
    df["date"] = pd.to_datetime(df["date"])
    df["cell"] = df["cell"].astype("int64")
    return df


# ---- cell-year (output of build_cell_year): cell, series, year, n_days
CELL_YEAR_COLUMNS = ["cell", "series", "year", "n_days"]


def cell_year_df(rows):
    """rows: (cell, series, year, n_days) -> DataFrame with int64 cell/year/n_days."""
    df = pd.DataFrame(rows, columns=CELL_YEAR_COLUMNS)
    return df.astype({"cell": "int64", "year": "int64", "n_days": "int64"})


# ---- l1_cal_monthly
MONTHLY_DEFAULTS = {"cell": 1, "series": "modis", "year": 2001, "month": 3,
                    "cell_days": 0, "partial": False, "n_unknown_days": 0}
MONTHLY_COLUMNS = ["cell", "year", "month", "series", "cell_days", "partial", "n_unknown_days"]


def monthly_df(rows):
    """l1_cal_monthly from a list of dicts (only what differs from the defaults)."""
    recs_ = [{**MONTHLY_DEFAULTS, **r} for r in rows]
    df = pd.DataFrame.from_records(recs_, columns=list(MONTHLY_DEFAULTS))
    for c in ("cell", "year", "month", "cell_days", "n_unknown_days"):
        df[c] = df[c].astype("int64")
    df["partial"] = df["partial"].astype(bool)
    return df[MONTHLY_COLUMNS]


# ---- l1_cal_annual
ANNUAL_COLUMNS = ["cell", "year", "series", "cell_days", "partial", "n_unknown_days"]


def annual_df(rows):
    """l1_cal_annual from a list of dicts (defaults: cell 1, 2001, modis, 0, False, 0)."""
    defaults = {"cell": 1, "year": 2001, "series": "modis", "cell_days": 0,
                "partial": False, "n_unknown_days": 0}
    df = pd.DataFrame.from_records([{**defaults, **r} for r in rows], columns=list(defaults))
    for c in ("cell", "year", "cell_days", "n_unknown_days"):
        df[c] = df[c].astype("int64")
    df["partial"] = df["partial"].astype(bool)
    return df[ANNUAL_COLUMNS]


# ---- l1_cal_coverage
def coverage_df(rows):
    """rows: (instrument, 'YYYY-MM-DD', n_rows_global) -> l1_cal_coverage."""
    df = pd.DataFrame(rows, columns=["instrument", "date", "n_rows_global"])
    df["date"] = pd.to_datetime(df["date"])
    df["n_rows_global"] = df["n_rows_global"].astype("int64")
    return df


def calendar(inst, start, values):
    """Consecutive days from `start` with the given counts: tuples (inst, date, n)."""
    d0 = dt.date.fromisoformat(start)
    return [(inst, (d0 + dt.timedelta(days=i)).isoformat(), v) for i, v in enumerate(values)]


# ---- processed/ (notebook 01 schema), for ADD-05 (`country` exists but the metrics ignore it)
PROCESSED_DEFAULTS = {
    "country": "Testland", "instrument": "MODIS", "satellite": "Terra",
    "latitude": 10.05, "longitude": 20.05, "acq_date": "2020-01-01",
    "type": 0, "confidence_class": "h",
}


def processed_df(rows):
    """processed/ rows with only the columns ADD-05 uses (dtypes as in notebook 01:
    type=Int8, confidence_class=string, acq_date=string). `rows` = dicts with what differs from the defaults."""
    df = pd.DataFrame.from_records([{**PROCESSED_DEFAULTS, **r} for r in rows],
                                   columns=list(PROCESSED_DEFAULTS))
    df["type"] = pd.array(df["type"], dtype="Int8")
    for c in ("acq_date", "confidence_class"):
        df[c] = df[c].astype("string")
    return df


def recs(df, cols=None):
    """List of dicts with None in place of NA, to compare exactly."""
    cols = cols or list(df.columns)
    return [{c: (None if pd.isna(r[c]) else r[c]) for c in cols} for r in df.to_dict("records")]


def tuples(df):
    """Rows as tuples (NA => None)."""
    return [tuple(None if pd.isna(v) else v for v in r) for r in df.itertuples(index=False, name=None)]
