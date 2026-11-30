"""ADD-05 (Batch 5): sensitivity of the cell-days to the `type` filter.

Pure function: DataFrame in the processed/ schema -> "tidy" table sorted by the keys.
Confidence is always `n`/`h` (NA and `l` are excluded in every variant); what varies is the
`type` filter. The key is the cell (`cell`, from `cell_key`; `country` is no longer a key) and the table
includes global rows `cell == GLOBAL_CELL` that sum the cells. Conventions in
spec/metodologia_metricas.md (7F, ADD-05 row).
"""
from __future__ import annotations

import pandas as pd

from .common import (ELIGIBLE_CONFIDENCE, GLOBAL_CELL, GRID_DEG, cell_key, parse_dates,
                     require_columns, valid_coords)

KEY = ["cell", "year", "instrument"]
OUT_COLUMNS = KEY + ["variant", "n_eligible", "n_cell_days", "delta_cell_days_pct"]
REQUIRED = ["instrument", "latitude", "longitude", "acq_date", "type", "confidence_class"]

DEFAULT_VARIANTS = {
    "default": {"types": (0,), "include_na_type": False},
    "no_type_filter": {"types": None, "include_na_type": True},
    "type0_or_unknown": {"types": (0,), "include_na_type": True},
}


def _empty() -> pd.DataFrame:
    out = pd.DataFrame({
        "cell": pd.Series([], dtype="int64"),
        "year": pd.Series([], dtype="int64"),
        "instrument": pd.Series([], dtype="string"),
        "variant": pd.Series([], dtype="string"),
        "n_eligible": pd.Series([], dtype="int64"),
        "n_cell_days": pd.Series([], dtype="int64"),
        "delta_cell_days_pct": pd.Series([], dtype="float64"),
    })
    return out[OUT_COLUMNS]


def _variant_mask(work: pd.DataFrame, spec: dict) -> pd.Series:
    """Rows that pass a variant: confidence n/h AND (allowed type, or NA type and
    include_na_type)."""
    type_na = work["type"].isna().to_numpy()
    if spec["types"] is None:
        type_ok = ~type_na
    else:
        type_ok = work["type"].isin(list(spec["types"])).fillna(False).to_numpy(dtype=bool)
    ok = type_ok | (type_na & bool(spec["include_na_type"]))
    return pd.Series(work["conf_ok"].to_numpy() & ok, index=work.index)


def add05_type_sensitivity(df: pd.DataFrame, variants: dict | None = None,
                           grid_deg: float = GRID_DEG) -> pd.DataFrame:
    """ADD-05: per (cell, year, instrument) and `type` filter variant, the rows that
    pass it (`n_eligible`), distinct (cell, day) pairs (`n_cell_days`; per cell it is the number of
    distinct days of that cell) and the percentage change in cell-days relative to `default` (NA if
    default has 0).

    Columns: cell, year, instrument, variant, n_eligible, n_cell_days, delta_cell_days_pct.
    Besides the per-cell rows (sparse: only cells with at least one row in some
    variant; variants with no rows have counts of 0) there is, per (year, instrument, variant), one
    global row `cell == GLOBAL_CELL` with the counts summed over the cells and the delta
    recomputed from those sums (the cells' deltas do not add up). Sorted by
    (cell, year, instrument, variant), so the global rows come first.

    Rows with an invalid date or invalid coordinates are left out. `variants` must contain the
    `default` key. The grid variant does not exist here (it belongs to L7).
    """
    variants = DEFAULT_VARIANTS if variants is None else variants
    if "default" not in variants:
        raise ValueError("variants must contain the 'default' key")
    require_columns(df, REQUIRED)

    date = parse_dates(df["acq_date"]).reset_index(drop=True)
    keep = date.notna().to_numpy() & valid_coords(df["latitude"], df["longitude"])
    work = pd.DataFrame({
        "instrument": df["instrument"].astype("string").fillna("unknown").to_numpy(),
        "latitude": df["latitude"].to_numpy(dtype="float64"),
        "longitude": df["longitude"].to_numpy(dtype="float64"),
        "type": df["type"].reset_index(drop=True),
        "date": date,
        "conf_ok": df["confidence_class"].isin(list(ELIGIBLE_CONFIDENCE))
                     .fillna(False).to_numpy(dtype=bool),
    })
    work = work[keep].reset_index(drop=True)
    if work.empty:
        return _empty()
    work["year"] = work["date"].dt.year.astype("int64")
    work["cell"] = cell_key(work["latitude"], work["longitude"], grid_deg).astype("int64")

    parts = []
    for name in sorted(variants):
        sub = work[_variant_mask(work, variants[name]).to_numpy()]
        if sub.empty:
            continue
        n_rows = sub.groupby(KEY, sort=True, observed=True).size().rename("n_eligible")
        n_days = (sub.drop_duplicates(KEY + ["date"])
                  .groupby(KEY, sort=True, observed=True).size().rename("n_cell_days"))
        part = pd.concat([n_rows, n_days], axis=1).reset_index()
        part["variant"] = name
        parts.append(part)
    if not parts:
        return _empty()
    counts = pd.concat(parts, ignore_index=True)

    groups = counts[KEY].drop_duplicates()
    grid = groups.merge(pd.DataFrame({"variant": sorted(variants)}), how="cross")
    per_cell = grid.merge(counts, on=KEY + ["variant"], how="left")
    for c in ("n_eligible", "n_cell_days"):
        per_cell[c] = per_cell[c].fillna(0).astype("int64")

    # global rows: only the counts add up (distinct cells => distinct (cell, day) pairs)
    total = (per_cell.groupby(["year", "instrument", "variant"], sort=True, observed=True)
             [["n_eligible", "n_cell_days"]].sum().reset_index())
    total["cell"] = GLOBAL_CELL
    out = pd.concat([total[per_cell.columns], per_cell], ignore_index=True)

    base = (out[out["variant"] == "default"][KEY + ["n_cell_days"]]
            .rename(columns={"n_cell_days": "n_default"}))
    out = out.merge(base, on=KEY, how="left")
    out["delta_cell_days_pct"] = (100.0 * (out["n_cell_days"] - out["n_default"])
                                  / out["n_default"].where(out["n_default"] != 0)).astype("float64")
    out["cell"] = out["cell"].astype("int64")
    out["year"] = out["year"].astype("int64")
    out = out[OUT_COLUMNS].sort_values(KEY + ["variant"]).reset_index(drop=True)
    return out
