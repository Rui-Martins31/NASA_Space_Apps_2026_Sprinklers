"""Batch 4 test helpers (part B): annual table in the `l1_cal_annual` schema (key `cell`)."""
import pandas as pd

ANNUAL_DEFAULTS = {"cell": 1, "series": "modis", "year": 2001,
                   "cell_days": 0, "partial": False, "n_unknown_days": 0}
ANNUAL_COLUMNS = ["cell", "year", "series", "cell_days", "partial", "n_unknown_days"]


def annual_df(rows):
    """l1_cal_annual from a list of dicts (only what differs from the defaults)."""
    recs = [{**ANNUAL_DEFAULTS, **r} for r in rows]
    df = pd.DataFrame.from_records(recs, columns=list(ANNUAL_DEFAULTS))
    for c in ("cell", "year", "cell_days", "n_unknown_days"):
        df[c] = df[c].astype("int64")
    df["partial"] = df["partial"].astype(bool)
    return df[ANNUAL_COLUMNS]


def annual_series(values, first_year=2000, **extra):
    """One annual row per value, consecutive years from first_year."""
    return [{"year": first_year + i, "cell_days": v, **extra} for i, v in enumerate(values)]
