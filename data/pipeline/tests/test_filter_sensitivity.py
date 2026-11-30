"""ADD-05 tests (sensitivity to the `type` filter), Batch 5.

Expected values computed by hand (see the comments). 0.1-degree cells, centers:
A = (10.05, 20.05), B = (10.15, 20.05), C = (10.25, 20.05) are in distinct cells
(CA < CB < CC as `cell` keys). With grid_deg=0.25, A and B fall in the same cell (ilat 400).
Output columns: cell, year, instrument, variant, n_eligible, n_cell_days, delta_cell_days_pct.
The output carries per-cell rows and, first (cell = -1 < any cell), the global rows
`cell == GLOBAL_CELL` with the counts summed and the delta recomputed from the sums.
"""
import datetime as dt
import math
import random

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from helpers_lote5 import processed_df, recs
from metrics.common import GLOBAL_CELL, cell_key
from metrics.filter_sensitivity import add05_type_sensitivity

G = GLOBAL_CELL
COLS = ["cell", "year", "instrument", "variant", "n_eligible", "n_cell_days",
        "delta_cell_days_pct"]
A = {"latitude": 10.05, "longitude": 20.05}
B = {"latitude": 10.15, "longitude": 20.05}
C = {"latitude": 10.25, "longitude": 20.05}


def ck(point, grid_deg=0.1):
    """`cell` (int) of a point {latitude, longitude}."""
    return int(cell_key([point["latitude"]], [point["longitude"]], grid_deg)[0])


CA, CB, CC = ck(A), ck(B), ck(C)
assert G < CA < CB < CC


def row(cell, year, instrument, variant, n_elig, n_cd, delta):
    return dict(cell=cell, year=year, instrument=instrument, variant=variant,
                n_eligible=n_elig, n_cell_days=n_cd, delta_cell_days_pct=delta)


def triple(cell, year, instrument, d, nt, t0u):
    """Rows of the 3 default variants; each argument is (n_eligible, n_cell_days, delta)."""
    return [row(cell, year, instrument, "default", *d),
            row(cell, year, instrument, "no_type_filter", *nt),
            row(cell, year, instrument, "type0_or_unknown", *t0u)]


def one_cell(cell, year, instrument, d, nt, t0u):
    """A single cell: the global rows (cell = -1) and the cell's rows have the same values."""
    return triple(G, year, instrument, d, nt, t0u) + triple(cell, year, instrument, d, nt, t0u)


# --------------------------------------------------------------------------- 1. manual
# MODIS / 2020. Rows (cell, day, type, conf, satellite):
#  r1 A 01-01 0  h Terra   r2 A 01-01 0  n Aqua    r3 B 01-01 0  h Terra
#  r4 A 01-02 NA h         r5 B 01-02 1  h         r6 A 01-03 0  l   (out in all of them)
#  r7 A 01-03 0  NA (out)  r8 C 01-04 2  n         r9 A 01-02 NA n   (same cell-day as r4)
# default (type 0, n/h):            r1 r2 r3          -> 3 rows; (A,01-01),(B,01-01) = 2
# no_type_filter (type != NA):      r1 r2 r3 r4 r5 r8 r9 -> 7; (A,01),(B,01),(A,02),(B,02),(C,04) = 5
# type0_or_unknown (0 or NA):       r1 r2 r3 r4 r9    -> 5; (A,01),(B,01),(A,02) = 3
# delta no_type = 100*(5-2)/2 = 150.0 ; delta t0u = 100*(3-2)/2 = 50.0   (global row)
# Per cell (rows, cell-days, delta):
#   A: default r1 r2 = 2/1 ; no_type r1 r2 r4 r9 = 4/2 (+100.0) ; t0u r1 r2 r4 r9 = 4/2 (+100.0)
#   B: default r3 = 1/1 ; no_type r3 r5 = 2/2 (+100.0) ; t0u r3 = 1/1 (0.0)
#   C: default 0/0 -> delta NA in all of them ; no_type r8 = 1/1 ; t0u 0/0
# Sum of the cells: default 3/2, no_type 7/5, t0u 5/3 = global row; the global delta (150.0, 50.0) comes from the
# sums and not from the mean of the cells' deltas.
@pytest.fixture
def d1():
    return processed_df([
        {**A, "acq_date": "2020-01-01", "satellite": "Terra"},
        {**A, "acq_date": "2020-01-01", "satellite": "Aqua", "confidence_class": "n"},
        {**B, "acq_date": "2020-01-01"},
        {**A, "acq_date": "2020-01-02", "type": pd.NA},
        {**B, "acq_date": "2020-01-02", "type": 1},
        {**A, "acq_date": "2020-01-03", "confidence_class": "l"},
        {**A, "acq_date": "2020-01-03", "confidence_class": pd.NA},
        {**C, "acq_date": "2020-01-04", "type": 2, "confidence_class": "n"},
        {**A, "acq_date": "2020-01-02", "type": pd.NA, "confidence_class": "n"},
    ])


def test_manual_example(d1):
    out = add05_type_sensitivity(d1)
    assert list(out.columns) == COLS
    assert recs(out) == (
        triple(G, 2020, "MODIS", (3, 2, 0.0), (7, 5, 150.0), (5, 3, 50.0))
        + triple(CA, 2020, "MODIS", (2, 1, 0.0), (4, 2, 100.0), (4, 2, 100.0))
        + triple(CB, 2020, "MODIS", (1, 1, 0.0), (2, 2, 100.0), (1, 1, 0.0))
        + triple(CC, 2020, "MODIS", (0, 0, None), (1, 1, None), (0, 0, None)))
    assert str(out["cell"].dtype) == "int64"
    assert str(out["year"].dtype) == "int64"
    assert str(out["n_eligible"].dtype) == "int64"
    assert str(out["n_cell_days"].dtype) == "int64"
    assert str(out["delta_cell_days_pct"].dtype) == "float64"
    assert list(out.index) == list(range(len(out)))


def test_global_rows_are_sums_of_cell_rows_and_delta_is_recomputed(d1):
    out = add05_type_sensitivity(d1)
    cells = out[out["cell"] != G]
    glob = out[out["cell"] == G].set_index(["year", "instrument", "variant"])
    summed = cells.groupby(["year", "instrument", "variant"])[["n_eligible", "n_cell_days"]].sum()
    assert_frame_equal(glob[["n_eligible", "n_cell_days"]].sort_index(), summed.sort_index())
    # simple mean of the cells' deltas (100, 100; C is NA) = 100 != global delta (150): ratios do not add up
    no_type = cells[cells["variant"] == "no_type_filter"]["delta_cell_days_pct"].dropna()
    assert no_type.mean() == 100.0
    assert glob.loc[(2020, "MODIS", "no_type_filter"), "delta_cell_days_pct"] == 150.0


def test_cell_rows_are_sparse_only_cells_with_eligible_rows(d1):
    # cell D (10.35) only has a low-confidence row: it does not appear
    extra = processed_df([{"latitude": 10.35, "longitude": 20.05, "confidence_class": "l"}])
    out = add05_type_sensitivity(pd.concat([d1, extra], ignore_index=True))
    assert sorted(set(out["cell"])) == [G, CA, CB, CC]


def test_input_is_not_modified(d1):
    before = d1.copy(deep=True)
    add05_type_sensitivity(d1)
    assert_frame_equal(d1, before)


# --------------------------------------------------------------------------- 2. empty
def test_empty_input_returns_empty_table_with_columns():
    out = add05_type_sensitivity(processed_df([]))
    assert list(out.columns) == COLS
    assert len(out) == 0
    assert str(out["cell"].dtype) == "int64"
    assert str(out["year"].dtype) == "int64"
    assert str(out["n_eligible"].dtype) == "int64"
    assert str(out["n_cell_days"].dtype) == "int64"
    assert str(out["delta_cell_days_pct"].dtype) == "float64"


def test_input_with_no_eligible_row_in_any_variant_is_empty():
    # l, NA and (type 0 with conf l) and (type NA with conf l): no variant accepts them
    df = processed_df([
        {**A, "confidence_class": "l"},
        {**A, "confidence_class": pd.NA},
        {**A, "type": pd.NA, "confidence_class": "l"},
        {**A, "type": 3, "confidence_class": pd.NA},
    ])
    out = add05_type_sensitivity(df)
    assert list(out.columns) == COLS
    assert len(out) == 0
    assert str(out["cell"].dtype) == "int64"


# --------------------------------------------------------------------------- 3. limites
@pytest.mark.parametrize("conf", ["l", None])
def test_low_or_missing_confidence_is_out_of_every_variant(conf):
    # one valid row (type 0, h, cell A) + l/NA rows of every type (cell B): only the valid one counts
    rows = [{**A, "acq_date": "2020-03-03"}]
    for t in (0, 1, 2, 3, pd.NA):
        rows.append({**B, "acq_date": "2020-03-04", "type": t,
                     "confidence_class": pd.NA if conf is None else conf})
    out = add05_type_sensitivity(processed_df(rows))
    assert recs(out) == one_cell(CA, 2020, "MODIS", (1, 1, 0.0), (1, 1, 0.0), (1, 1, 0.0))


@pytest.mark.parametrize("t", [1, 2, 3])
def test_types_1_2_3_only_enter_no_type_filter(t):
    out = add05_type_sensitivity(processed_df([{**A, "type": t}]))
    # default with no cell-days => delta NA
    assert recs(out) == one_cell(CA, 2020, "MODIS", (0, 0, None), (1, 1, None), (0, 0, None))


def test_na_type_enters_only_no_type_filter_and_type0_or_unknown():
    out = add05_type_sensitivity(processed_df([{**A, "type": pd.NA, "confidence_class": "n"}]))
    assert recs(out) == one_cell(CA, 2020, "MODIS", (0, 0, None), (1, 1, None), (1, 1, None))


def test_group_only_reached_by_other_variants_and_all_rejected_group_absent():
    # A (2020): only one row with type NA (conf h) => default 0 (delta NA), the others 1/1 (delta NA).
    # B (2021): only rows with confidence l => no eligible row in any variant => does not appear.
    df = processed_df([
        {**A, "acq_date": "2020-05-05", "type": pd.NA},
        {**B, "acq_date": "2021-05-05", "confidence_class": "l"},
    ])
    out = add05_type_sensitivity(df)
    assert recs(out) == one_cell(CA, 2020, "MODIS", (0, 0, None), (1, 1, None), (1, 1, None))


def test_two_satellites_same_cell_day_count_once_in_cell_days_twice_in_rows():
    df = processed_df([
        {**A, "satellite": "Terra"},
        {**A, "satellite": "Aqua", "confidence_class": "n"},
    ])
    out = add05_type_sensitivity(df)
    assert recs(out) == one_cell(CA, 2020, "MODIS", (2, 1, 0.0), (2, 1, 0.0), (2, 1, 0.0))


def test_two_detections_same_cell_day_same_satellite():
    # A (10.05, 20.05) and A' (10.0501, 20.0499) are in the same 0.1 cell (ilat 1000, ilon 2000)
    df = processed_df([
        {**A},
        {"latitude": 10.0501, "longitude": 20.0499},
        {"latitude": 10.0501, "longitude": 20.0499, "type": pd.NA},
    ])
    out = add05_type_sensitivity(df)
    # default: 2 rows, 1 cell-day; the other variants: 3 rows, 1 cell-day (delta 0)
    assert recs(out) == one_cell(CA, 2020, "MODIS", (2, 1, 0.0), (3, 1, 0.0), (3, 1, 0.0))


def test_same_cell_on_different_days_counts_separately():
    df = processed_df([{**A, "acq_date": "2020-01-01"}, {**A, "acq_date": "2020-01-02"}])
    out = add05_type_sensitivity(df)
    assert recs(out) == one_cell(CA, 2020, "MODIS", (2, 2, 0.0), (2, 2, 0.0), (2, 2, 0.0))


def test_invalid_dates_and_coordinates_are_ignored():
    bad_dates = ["2020-13-01", "2020-02-30", "garbage", pd.NA]
    bad_coords = [
        {"latitude": float("nan"), "longitude": 20.05},
        {"latitude": 10.05, "longitude": float("inf")},
        {"latitude": 91.0, "longitude": 20.05},
        {"latitude": 10.05, "longitude": -180.5},
    ]
    rows = [{**A, "acq_date": "2020-01-01"}]
    rows += [{**B, "acq_date": d} for d in bad_dates]
    rows += [{**c, "acq_date": "2020-01-01"} for c in bad_coords]
    rows += [{**c, "acq_date": "2020-01-01", "type": pd.NA} for c in bad_coords]
    out = add05_type_sensitivity(processed_df(rows))
    assert recs(out) == one_cell(CA, 2020, "MODIS", (1, 1, 0.0), (1, 1, 0.0), (1, 1, 0.0))


def test_year_boundary_is_taken_from_acq_date():
    # 2020: r1 (type 0). 2021: r2 (type 0, 01-01), r3 (type NA, 01-02).
    # 2020: all 1/1/0.0. 2021: default 1/1; no_type 2/2 -> 100.0; t0u 2/2 -> 100.0
    df = processed_df([
        {**A, "acq_date": "2020-12-31"},
        {**A, "acq_date": "2021-01-01"},
        {**A, "acq_date": "2021-01-02", "type": pd.NA},
    ])
    out = add05_type_sensitivity(df)
    y20, y21 = ((1, 1, 0.0), (1, 1, 0.0), (1, 1, 0.0)), ((1, 1, 0.0), (2, 2, 100.0), (2, 2, 100.0))
    assert recs(out) == (triple(G, 2020, "MODIS", *y20) + triple(G, 2021, "MODIS", *y21)
                         + triple(CA, 2020, "MODIS", *y20) + triple(CA, 2021, "MODIS", *y21))


def test_same_cell_and_day_in_different_years_are_not_merged():
    # same cell, same month/day, different years: each year has its own cell-day
    df = processed_df([{**A, "acq_date": "2020-06-06"}, {**A, "acq_date": "2021-06-06"}])
    out = add05_type_sensitivity(df)
    assert [(r["cell"], r["year"], r["n_cell_days"]) for r in recs(out)] == (
        [(G, 2020, 1)] * 3 + [(G, 2021, 1)] * 3 + [(CA, 2020, 1)] * 3 + [(CA, 2021, 1)] * 3)


def test_multiple_cells_and_instruments_are_independent_and_sorted():
    # MODIS/2020, cell A: 01-01 type 0 h                            -> 1/1 in all of them
    # VIIRS/2020, cell A: 01-01 type 0 n ; 01-02 type 1 h           -> default 1/1; no_type 2/2 (+100); t0u 1/1
    # MODIS/2020, cell B: 01-01 type NA n                           -> default 0 (NA); rest 1/1 (NA)
    # Global MODIS: default 1/1, no_type 2/2 (+100.0), t0u 2/2 (+100.0) (sums of cells A and B; A's delta
    # is 0.0 and B's is NA, so the global delta is neither the sum nor the mean of the cells' deltas).
    # Global VIIRS = cell A. Order: cell (-1, A, B), then year, instrument, variant.
    df = processed_df([
        {**A, "acq_date": "2020-01-01"},
        {**A, "acq_date": "2020-01-01", "instrument": "VIIRS", "satellite": "N20",
         "confidence_class": "n"},
        {**A, "acq_date": "2020-01-02", "instrument": "VIIRS", "satellite": "N20", "type": 1},
        {**B, "acq_date": "2020-01-01", "type": pd.NA, "confidence_class": "n"},
    ])
    out = add05_type_sensitivity(df)
    viirs_a = ((1, 1, 0.0), (2, 2, 100.0), (1, 1, 0.0))
    assert recs(out) == (
        triple(G, 2020, "MODIS", (1, 1, 0.0), (2, 2, 100.0), (2, 2, 100.0))
        + triple(G, 2020, "VIIRS", *viirs_a)
        + triple(CA, 2020, "MODIS", (1, 1, 0.0), (1, 1, 0.0), (1, 1, 0.0))
        + triple(CA, 2020, "VIIRS", *viirs_a)
        + triple(CB, 2020, "MODIS", (0, 0, None), (1, 1, None), (1, 1, None)))


def test_country_column_is_ignored_and_not_required():
    # two "countries" on the same cell-day = 1 cell-day (country is no longer a key); it also runs without the column
    df = processed_df([{**A, "country": "ES"}, {**A, "country": "PT", "satellite": "Aqua"}])
    out = add05_type_sensitivity(df)
    assert recs(out) == one_cell(CA, 2020, "MODIS", (2, 1, 0.0), (2, 1, 0.0), (2, 1, 0.0))
    assert_frame_equal(add05_type_sensitivity(df.drop(columns=["country"])), out)


def test_missing_instrument_becomes_unknown_group():
    df = processed_df([{**A, "country": pd.NA, "instrument": pd.NA}])
    out = add05_type_sensitivity(df)
    assert recs(out) == one_cell(CA, 2020, "unknown", (1, 1, 0.0), (1, 1, 0.0), (1, 1, 0.0))


def test_grid_deg_is_used():
    # A and B on the same day: 2 cells at 0.1 degrees (global 2 cell-days), 1 at 0.25 degrees
    df = processed_df([{**A}, {**B}])
    fine = add05_type_sensitivity(df)
    coarse = add05_type_sensitivity(df, grid_deg=0.25)
    assert [(r["cell"], r["n_cell_days"]) for r in recs(fine)] == (
        [(G, 2)] * 3 + [(CA, 1)] * 3 + [(CB, 1)] * 3)
    c25 = ck(A, 0.25)
    assert c25 == ck(B, 0.25) and c25 not in (CA, CB)
    assert [(r["cell"], r["n_cell_days"]) for r in recs(coarse)] == [(G, 1)] * 3 + [(c25, 1)] * 3
    assert [r["n_eligible"] for r in recs(coarse)] == [2] * 6


def test_cells_use_scaled_integers_not_float_division():
    # floor((-89.9+90)/0.1) in float gives 0 (wrong); in integers it is 1. -89.9 -> ilat 1 and -89.95 -> ilat 0:
    # two distinct cells (keys 1*3600+0 and 0*3600+1800) and 2 cell-days in the global row.
    p1, p2 = {"latitude": -89.9, "longitude": 0.05}, {"latitude": -89.95, "longitude": 0.05}
    out = add05_type_sensitivity(processed_df([p1, p2]))
    assert sorted(set(out["cell"]) - {G}) == sorted([ck(p1), ck(p2)]) == [1800, 3600 + 1800]
    assert [r["n_cell_days"] for r in recs(out)] == [2] * 3 + [1] * 6


# ------------------------------------------------------------ custom variants
# MODIS/2020, cells A/B, January days:
#  1 A 01-01 t0 h   2 A 01-02 t1 h   3 B 01-02 t2 n   4 B 01-03 t3 h
#  5 A 01-03 tNA h  6 A 01-03 t2 l (out in all of them)
# default (0):            {1}       -> A 1/1 ; B 0/0
# any_known (None,False): {1,2,3,4} -> A {1,2} 2/2 (+100.0) ; B {3,4} 2/2 (NA: B's default is 0)
# t01 (0,1):              {1,2}     -> A 2/2 (+100.0) ; B 0/0 (NA)
# types12 (1,2):          {2,3}     -> A {2} 1/1 (0.0) ; B {3} 1/1 (NA)
# unknown_only ((),True): {5}       -> A 1/1 (0.0) ; B 0/0 (NA)
# global (sums): default 1/1 ; any_known 4/4 (+300.0) ; t01 2/2 (+100.0) ; types12 2/2 (+100.0) ; unknown_only 1/1 (0.0)
CUSTOM = {
    "default": {"types": (0,), "include_na_type": False},
    "any_known": {"types": None, "include_na_type": False},
    "t01": {"types": (0, 1), "include_na_type": False},
    "types12": {"types": (1, 2), "include_na_type": False},
    "unknown_only": {"types": (), "include_na_type": True},
}


def test_custom_variants():
    df = processed_df([
        {**A, "acq_date": "2020-01-01"},
        {**A, "acq_date": "2020-01-02", "type": 1},
        {**B, "acq_date": "2020-01-02", "type": 2, "confidence_class": "n"},
        {**B, "acq_date": "2020-01-03", "type": 3},
        {**A, "acq_date": "2020-01-03", "type": pd.NA},
        {**A, "acq_date": "2020-01-03", "type": 2, "confidence_class": "l"},
    ])
    out = add05_type_sensitivity(df, variants=CUSTOM)
    assert recs(out) == [
        row(G, 2020, "MODIS", "any_known", 4, 4, 300.0),
        row(G, 2020, "MODIS", "default", 1, 1, 0.0),
        row(G, 2020, "MODIS", "t01", 2, 2, 100.0),
        row(G, 2020, "MODIS", "types12", 2, 2, 100.0),
        row(G, 2020, "MODIS", "unknown_only", 1, 1, 0.0),
        row(CA, 2020, "MODIS", "any_known", 2, 2, 100.0),
        row(CA, 2020, "MODIS", "default", 1, 1, 0.0),
        row(CA, 2020, "MODIS", "t01", 2, 2, 100.0),
        row(CA, 2020, "MODIS", "types12", 1, 1, 0.0),
        row(CA, 2020, "MODIS", "unknown_only", 1, 1, 0.0),
        row(CB, 2020, "MODIS", "any_known", 2, 2, None),
        row(CB, 2020, "MODIS", "default", 0, 0, None),
        row(CB, 2020, "MODIS", "t01", 0, 0, None),
        row(CB, 2020, "MODIS", "types12", 1, 1, None),
        row(CB, 2020, "MODIS", "unknown_only", 0, 0, None),
    ]


def test_custom_variants_with_only_default_gives_only_default_rows():
    # B only has a type 1 row, which the default does not accept: B does not appear
    out = add05_type_sensitivity(processed_df([{**A}, {**B, "type": 1}]),
                                 variants={"default": {"types": (0,), "include_na_type": False}})
    assert recs(out) == [row(G, 2020, "MODIS", "default", 1, 1, 0.0),
                         row(CA, 2020, "MODIS", "default", 1, 1, 0.0)]


def test_custom_default_defines_the_baseline_and_the_default_defaults_are_not_merged():
    # custom default = type 1; variant "t0" = type 0. Rows: A t0, B t1, C t1.
    # global: default 2/2 ; t0 1/1 -> delta = 100*(1-2)/2 = -50.0 ; "no_type_filter" does not exist.
    # A: default 0/0 (delta NA) and t0 1/1 (NA) ; B and C: default 1/1 (0.0) and t0 0/0 (-100.0)
    variants = {"default": {"types": (1,), "include_na_type": False},
                "t0": {"types": (0,), "include_na_type": False}}
    df = processed_df([{**A}, {**B, "type": 1}, {**C, "type": 1}])
    out = add05_type_sensitivity(df, variants=variants)
    assert recs(out) == [
        row(G, 2020, "MODIS", "default", 2, 2, 0.0),
        row(G, 2020, "MODIS", "t0", 1, 1, -50.0),
        row(CA, 2020, "MODIS", "default", 0, 0, None),
        row(CA, 2020, "MODIS", "t0", 1, 1, None),
        row(CB, 2020, "MODIS", "default", 1, 1, 0.0),
        row(CB, 2020, "MODIS", "t0", 0, 0, -100.0),
        row(CC, 2020, "MODIS", "default", 1, 1, 0.0),
        row(CC, 2020, "MODIS", "t0", 0, 0, -100.0),
    ]


def test_variants_without_default_raises():
    with pytest.raises(ValueError, match="default"):
        add05_type_sensitivity(processed_df([{**A}]),
                               variants={"x": {"types": (0,), "include_na_type": False}})


def test_variants_without_default_raises_even_on_empty_input():
    with pytest.raises(ValueError, match="default"):
        add05_type_sensitivity(processed_df([]),
                               variants={"x": {"types": (0,), "include_na_type": False}})


@pytest.mark.parametrize("col", ["instrument", "latitude", "longitude",
                                 "acq_date", "type", "confidence_class"])
def test_missing_column_raises(col):
    df = processed_df([{**A}]).drop(columns=[col])
    # `except Exception` + assert: a KeyError (missing validation) fails on an assertion, not on a runtime error
    try:
        add05_type_sensitivity(df)
    except Exception as exc:  # noqa: BLE001
        assert isinstance(exc, ValueError) and col in str(exc)
    else:
        pytest.fail("should have raised ValueError")


def test_satellite_column_is_not_required():
    df = processed_df([{**A}, {**A, "satellite": "Aqua"}]).drop(columns=["satellite"])
    out = add05_type_sensitivity(df)
    assert recs(out) == one_cell(CA, 2020, "MODIS", (2, 1, 0.0), (2, 1, 0.0), (2, 1, 0.0))


# ------------------------------------------------------------------ 4. row order
def random_rows(rng, n):
    """Random rows (fixed seed) in a small area, so that there are many cell-day
    collisions; includes invalid dates and coordinates, type NA and confidences l/NA."""
    dates = ["2020-12-28", "2020-12-30", "2020-12-31", "2021-01-01", "2021-01-02", "2021-01-03",
             "2020-13-01", "garbage", None]
    rows = []
    for _ in range(n):
        lat = 10 + rng.randint(0, 3000) / 10000
        lon = 20 + rng.randint(0, 2000) / 10000
        k = rng.random()
        if k < 0.03:
            lat = float("nan")
        elif k < 0.06:
            lon = 181.0
        rows.append({
            "country": rng.choice(["Aland", "Bland"]),
            "instrument": rng.choice(["MODIS", "VIIRS"]),
            "satellite": rng.choice(["Terra", "Aqua", "N20"]),
            "latitude": lat, "longitude": lon,
            "acq_date": rng.choice(dates),
            "type": rng.choice([0, 0, 0, 1, 2, 3, pd.NA]),
            "confidence_class": rng.choice(["h", "n", "l", pd.NA, "h", "n"]),
        })
    return rows


def test_row_order_does_not_change_the_result():
    df = processed_df(random_rows(random.Random(7), 400))
    base = add05_type_sensitivity(df)
    for seed in (1, 2, 3):
        shuffled = df.sample(frac=1.0, random_state=seed)
        assert_frame_equal(add05_type_sensitivity(shuffled), base)
    assert_frame_equal(add05_type_sensitivity(df.iloc[::-1]), base)


# --------------------------------------------------------- 5. oracle and invariants
def oracle(rows, variants):
    """Pure Python: sets/dictionaries, cell by its own integer arithmetic (0.1 degrees: 3600 columns).
    Returns the per-cell rows and the global ones (cell = -1), sorted like the function."""
    def valid_date(s):
        if s is None or s is pd.NA:
            return None
        try:
            return dt.datetime.strptime(s, "%Y-%m-%d").date()
        except ValueError:
            return None

    def cell(lat, lon):
        ilat = min(round((lat + 90) * 10000) // 1000, 1799)
        ilon = min(round((lon + 180) * 10000) // 1000, 3599)
        return ilat * 3600 + ilon

    n_rows, days = {}, {}
    for r in rows:
        d = valid_date(r["acq_date"])
        lat, lon = r["latitude"], r["longitude"]
        if d is None or not (math.isfinite(lat) and math.isfinite(lon)
                             and abs(lat) <= 90 and abs(lon) <= 180):
            continue
        conf, t = r["confidence_class"], r["type"]
        if conf is pd.NA or conf not in ("n", "h"):
            continue
        for name, spec in variants.items():
            if t is pd.NA:
                ok = spec["include_na_type"]
            else:
                ok = spec["types"] is None or t in spec["types"]
            if ok:
                key = (cell(lat, lon), d.year, r["instrument"], name)
                n_rows[key] = n_rows.get(key, 0) + 1
                days.setdefault(key, set()).add(d)
    # global counts = sum of the cells (cell-day = (cell, day) pair)
    glob_rows, glob_days = {}, {}
    for (c, y, inst, name), n in n_rows.items():
        glob_rows[(y, inst, name)] = glob_rows.get((y, inst, name), 0) + n
        glob_days[(y, inst, name)] = glob_days.get((y, inst, name), 0) + len(days[(c, y, inst, name)])
    out = []
    groups = sorted({(-1, *k[1:3]) for k in n_rows} | {k[:3] for k in n_rows})
    for g in groups:
        is_global = g[0] == -1
        cnt_days = ((lambda k: glob_days.get(k[1:], 0)) if is_global else (lambda k: len(days.get(k, ()))))
        cnt_rows = ((lambda k: glob_rows.get(k[1:], 0)) if is_global else (lambda k: n_rows.get(k, 0)))
        base = cnt_days(g + ("default",))
        for name in sorted(variants):
            key = g + (name,)
            n_cd = cnt_days(key)
            delta = None if base == 0 else 100.0 * (n_cd - base) / base
            out.append(dict(cell=g[0], year=g[1], instrument=g[2], variant=name,
                            n_eligible=cnt_rows(key), n_cell_days=n_cd, delta_cell_days_pct=delta))
    return out


DEFAULT_VARIANTS = {
    "default": {"types": (0,), "include_na_type": False},
    "no_type_filter": {"types": None, "include_na_type": True},
    "type0_or_unknown": {"types": (0,), "include_na_type": True},
}


def _assert_matches(got, expected):
    assert len(got) == len(expected)
    for g, e in zip(got, expected):
        assert {k: v for k, v in g.items() if k != "delta_cell_days_pct"} == \
               {k: v for k, v in e.items() if k != "delta_cell_days_pct"}
        if e["delta_cell_days_pct"] is None:
            assert g["delta_cell_days_pct"] is None
        else:
            assert g["delta_cell_days_pct"] == pytest.approx(e["delta_cell_days_pct"], abs=1e-9)


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_matches_independent_oracle_default_variants(seed):
    rows = random_rows(random.Random(seed), 600)
    out = add05_type_sensitivity(processed_df(rows))
    expected = oracle(rows, DEFAULT_VARIANTS)
    assert len(expected) > 20
    assert len({e["cell"] for e in expected}) > 3        # several cells and the global one
    _assert_matches(recs(out), expected)


def test_matches_independent_oracle_custom_variants():
    rows = random_rows(random.Random(21), 600)
    out = add05_type_sensitivity(processed_df(rows), variants=CUSTOM)
    _assert_matches(recs(out), oracle(rows, CUSTOM))


def test_invariants_on_random_data():
    out = add05_type_sensitivity(processed_df(random_rows(random.Random(5), 800)))
    assert len(out) > 0 and len(out) % 3 == 0
    assert (out["n_cell_days"] <= out["n_eligible"]).all()
    for _, g in out.groupby(["cell", "year", "instrument"]):
        by = g.set_index("variant")
        assert by.loc["no_type_filter", "n_eligible"] >= by.loc["type0_or_unknown", "n_eligible"]
        assert by.loc["type0_or_unknown", "n_eligible"] >= by.loc["default", "n_eligible"]
        assert by.loc["no_type_filter", "n_cell_days"] >= by.loc["type0_or_unknown", "n_cell_days"]
        assert by.loc["type0_or_unknown", "n_cell_days"] >= by.loc["default", "n_cell_days"]
        assert by.loc["no_type_filter", "n_eligible"] > 0 or by.loc["default", "n_eligible"] > 0
        assert by.loc["default", "delta_cell_days_pct"] in (0.0,) or pd.isna(
            by.loc["default", "delta_cell_days_pct"])


def test_global_rows_equal_sum_of_cell_rows_on_random_data():
    out = add05_type_sensitivity(processed_df(random_rows(random.Random(9), 800)))
    cells, glob = out[out["cell"] != G], out[out["cell"] == G]
    key = ["year", "instrument", "variant"]
    summed = cells.groupby(key)[["n_eligible", "n_cell_days"]].sum().reset_index()
    got = glob[key + ["n_eligible", "n_cell_days"]].reset_index(drop=True)
    assert_frame_equal(got, summed.astype(got.dtypes.to_dict()), check_dtype=False)
    assert glob["cell"].is_monotonic_increasing and out["cell"].iloc[:len(glob)].eq(G).all()   # global rows first
    # the global row always has a cell-day count >= that of any of its cells
    merged = cells.merge(glob, on=key, suffixes=("", "_g"))
    assert (merged["n_cell_days"] <= merged["n_cell_days_g"]).all()
