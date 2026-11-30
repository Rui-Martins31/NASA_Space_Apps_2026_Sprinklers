"""Batch 5 tests: build_cell_year (per cell) and ESP-02, ESP-03, ESP-06 (population statistics).

`country` is no longer a key: build_cell_year is the per-cell table (cell, series, year, n_days) and the
ESP-02/03/06 statistics come out with `cell = GLOBAL_CELL` (-1) over all the cells received.
Expected values computed by hand (see the comments in each test).
"""
import random

import pandas as pd
import pytest

from helpers_lote5 import CELL_YEAR_COLUMNS, cell_days_df, tuples
from metrics.cell_recurrence import build_cell_year
from metrics.common import GLOBAL_CELL

G = GLOBAL_CELL


# ------------------------------------------------------------------ build_cell_year
# cell 10: MODIS 2020-01-01 (Terra and Aqua = 1 day), 2020-01-02; VIIRS 2020-01-02, 2020-01-03;
#          MODIS 2021-01-01.   cell 11: VIIRS 2020-05-05.   cell 12: MODIS 2020-01-01.
# modis    c10 2020 = {01-01, 01-02} = 2 ; c10 2021 = 1 ; c12 2020 = 1
# viirs    c10 2020 = {01-02, 01-03} = 2 ; c11 2020 = 1
# combined c10 2020 = {01-01, 01-02, 01-03} = 3 (01-02 in both sensors counts 1) ; c10 2021 = 1 ;
#          c11 2020 = 1 ; c12 2020 = 1
ROWS = [
    ("2020-01-01", 10, "MODIS", "Terra"),
    ("2020-01-01", 10, "MODIS", "Aqua"),
    ("2020-01-02", 10, "MODIS", "Terra"),
    ("2020-01-02", 10, "VIIRS", "N20"),
    ("2020-01-03", 10, "VIIRS", "N20"),
    ("2021-01-01", 10, "MODIS", "Terra"),
    ("2020-05-05", 11, "VIIRS", "N20"),
    ("2020-01-01", 12, "MODIS", "Terra"),
]
EXPECTED = [
    (10, "combined", 2020, 3), (10, "combined", 2021, 1), (10, "modis", 2020, 2), (10, "modis", 2021, 1),
    (10, "viirs", 2020, 2),
    (11, "combined", 2020, 1), (11, "viirs", 2020, 1),
    (12, "combined", 2020, 1), (12, "modis", 2020, 1),
]


def test_build_cell_year_manual_example():
    out = build_cell_year(cell_days_df(ROWS))
    assert list(out.columns) == CELL_YEAR_COLUMNS == ["cell", "series", "year", "n_days"]
    assert tuples(out) == EXPECTED
    assert all(out[c].dtype == "int64" for c in ("cell", "year", "n_days"))
    assert list(out.index) == list(range(len(out)))


def test_build_cell_year_is_sparse_only_cells_with_detections():
    out = build_cell_year(cell_days_df(ROWS))
    assert set(out["cell"]) == {10, 11, 12}                       # no cell without a detection
    assert (out["n_days"] >= 1).all()
    assert out.duplicated(["cell", "series", "year"]).sum() == 0


def test_build_cell_year_ignores_extra_country_column():
    # `country` may exist in the input but is no longer a key: two "countries" on the same cell-day count 1 day
    base = cell_days_df(ROWS)
    with_country = base.assign(country=["ES", "PT"] * 4)
    pd.testing.assert_frame_equal(build_cell_year(with_country), build_cell_year(base))
    twice = pd.concat([base.assign(country="ES"), base.assign(country="PT")], ignore_index=True)
    pd.testing.assert_frame_equal(build_cell_year(twice), build_cell_year(base))


def test_build_cell_year_empty_keeps_columns_and_dtypes():
    out = build_cell_year(cell_days_df([]))
    assert list(out.columns) == CELL_YEAR_COLUMNS
    assert len(out) == 0
    assert all(out[c].dtype == "int64" for c in ("cell", "year", "n_days"))


def test_build_cell_year_year_boundary_and_leap_day():
    rows = [("2020-12-31", 5, "MODIS", "Terra"), ("2021-01-01", 5, "MODIS", "Terra"),
            ("2020-02-29", 5, "MODIS", "Aqua")]
    out = build_cell_year(cell_days_df(rows))
    # 2020: {02-29, 12-31} = 2 ; 2021: {01-01} = 1 (only the modis and combined series, identical)
    assert tuples(out) == [(5, "combined", 2020, 2), (5, "combined", 2021, 1),
                           (5, "modis", 2020, 2), (5, "modis", 2021, 1)]


def test_build_cell_year_only_viirs_has_no_modis_rows():
    out = build_cell_year(cell_days_df([("2019-03-03", 1, "VIIRS", "N20")]))
    assert tuples(out) == [(1, "combined", 2019, 1), (1, "viirs", 2019, 1)]


def test_build_cell_year_timestamps_within_a_day_count_once():
    df = cell_days_df([("2020-01-01", 3, "MODIS", "Terra"), ("2020-01-01", 3, "MODIS", "Aqua")])
    df["date"] = pd.to_datetime(["2020-01-01 03:00", "2020-01-01 21:30"])
    assert tuples(build_cell_year(df)) == [(3, "combined", 2020, 1), (3, "modis", 2020, 1)]


def test_build_cell_year_is_order_invariant():
    base = build_cell_year(cell_days_df(ROWS))
    rows = list(ROWS)
    random.Random(7).shuffle(rows)
    pd.testing.assert_frame_equal(build_cell_year(cell_days_df(rows)), base)


def test_build_cell_year_duplicate_input_rows_do_not_change_result():
    pd.testing.assert_frame_equal(build_cell_year(cell_days_df(ROWS + ROWS)),
                                  build_cell_year(cell_days_df(ROWS)))


@pytest.mark.parametrize("bad, match", [
    (lambda d: d.drop(columns=["cell"]), "cell"),
    (lambda d: d.drop(columns=["date"]), "date"),
    (lambda d: d.drop(columns=["instrument"]), "instrument"),
    (lambda d: d.assign(instrument=d["instrument"].replace({"VIIRS": "AVHRR"})), "instrument"),
    (lambda d: d.assign(cell=d["cell"].astype("float64").where(d["cell"] != 11)), "cell"),
    (lambda d: d.assign(date=d["date"].where(d["cell"] != 11)), "date"),
    (lambda d: d.assign(cell=d["cell"].where(d["cell"] != 11, G)), "negative"),
])
def test_build_cell_year_rejects_bad_input(bad, match):
    with pytest.raises(ValueError, match=match):
        build_cell_year(bad(cell_days_df(ROWS)))


def test_build_cell_year_matches_pure_python_oracle_and_series_invariants():
    rng = random.Random(2024)
    rows = [(f"{rng.choice([2018, 2019, 2020])}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
             rng.randint(0, 6), rng.choice(["MODIS", "VIIRS"]), rng.choice(["Terra", "Aqua", "N20"]))
            for _ in range(400)]
    out = build_cell_year(cell_days_df(rows))
    days = {}                                   # (cell, series, year) -> set of dates
    for date, cell, inst, _sat in rows:
        for series in (inst.lower(), "combined"):
            days.setdefault((cell, series, int(date[:4])), set()).add(date)
    assert tuples(out) == sorted((*k, len(v)) for k, v in days.items())
    by = {(r[0], r[1], r[2]): r[3] for r in tuples(out)}
    for (cell, series, year), n in by.items():
        if series != "combined":
            continue
        m, v = by.get((cell, "modis", year), 0), by.get((cell, "viirs", year), 0)
        assert max(m, v) <= n <= m + v


# ================================================================== ESP-02, ESP-03, ESP-06
import math  # noqa: E402
import statistics  # noqa: E402

from helpers_lote5 import cell_year_df, recs  # noqa: E402
from metrics.cell_recurrence import (esp02_active_cells, esp03_recurrence,  # noqa: E402
                                     esp06_cell_years_active, esp06_interannual)

ESP02_COLUMNS = ["cell", "series", "year", "n_active_cells"]
ESP03_COLUMNS = ["cell", "series", "year", "n_active_cells", "mean_days", "median_days", "p90_days",
                 "max_days", "n_cells_1d", "n_cells_2_5d", "n_cells_6_15d", "n_cells_16plus"]
ESP06_COLUMNS = ["cell", "series", "n_years_analysed", "n_cells", "n_cells_2plus_years",
                 "pct_cells_2plus", "mean_years_per_cell", "max_years"]
ESP06_CELL_COLUMNS = ["cell", "series", "n_years_active", "n_years_valid"]
ESP02_DTYPES = {"cell": "int64", "series": "object", "year": "int64", "n_active_cells": "int64"}
ESP03_DTYPES = {"cell": "int64", "series": "object", "year": "int64", "n_active_cells": "int64",
                "mean_days": "float64", "median_days": "float64", "p90_days": "float64", "max_days": "int64",
                "n_cells_1d": "int64", "n_cells_2_5d": "int64", "n_cells_6_15d": "int64",
                "n_cells_16plus": "int64"}
ESP06_DTYPES = {"cell": "int64", "series": "object", "n_years_analysed": "int64", "n_cells": "int64",
                "n_cells_2plus_years": "int64", "pct_cells_2plus": "float64",
                "mean_years_per_cell": "float64", "max_years": "Int64"}
ESP06_CELL_DTYPES = {"cell": "int64", "series": "object", "n_years_active": "int64",
                     "n_years_valid": "int64"}


def _dtypes(df):
    return df.dtypes.astype(str).to_dict()


def _shuffled(rows, seed):
    rows = list(rows)
    random.Random(seed).shuffle(rows)
    return rows


def _eligible_df(rows):
    """Synthetic eligible_years: (series, year) -> DataFrame with int64 year."""
    return pd.DataFrame(rows, columns=["series", "year"]).astype({"year": "int64"})


# ------------------------------------------------------------------ ESP-02
# The value of n_days does not matter: each cell with n_days >= 1 counts once (cell 3 of modis/2020 has 40 days).
# modis 2020: cells 1, 2, 3 = 3 ; modis 2021: cell 1 = 1 ; viirs 2020: cell 2 = 1
# combined 2020: cells 1, 2, 3 = 3 ; every global row carries cell = -1
CY02 = [
    (1, "modis", 2020, 3), (2, "modis", 2020, 1), (3, "modis", 2020, 40),
    (1, "modis", 2021, 2),
    (2, "viirs", 2020, 1),
    (1, "combined", 2020, 3), (2, "combined", 2020, 2), (3, "combined", 2020, 40),
]
EXPECTED02 = [
    (G, "combined", 2020, 3), (G, "modis", 2020, 3), (G, "modis", 2021, 1), (G, "viirs", 2020, 1),
]


def test_esp02_manual_example():
    out = esp02_active_cells(cell_year_df(CY02))
    assert list(out.columns) == ESP02_COLUMNS
    assert tuples(out) == EXPECTED02
    assert _dtypes(out) == ESP02_DTYPES
    assert list(out.index) == list(range(len(out)))


def test_esp02_empty_keeps_columns_and_dtypes():
    out = esp02_active_cells(cell_year_df([]))
    assert list(out.columns) == ESP02_COLUMNS
    assert len(out) == 0
    assert _dtypes(out) == ESP02_DTYPES


def test_esp02_single_cell_with_one_day_counts():
    out = esp02_active_cells(cell_year_df([(9, "viirs", 2019, 1)]))
    assert tuples(out) == [(G, "viirs", 2019, 1)]


def test_esp02_is_order_invariant():
    base = esp02_active_cells(cell_year_df(CY02))
    for seed in (1, 2, 3):
        pd.testing.assert_frame_equal(esp02_active_cells(cell_year_df(_shuffled(CY02, seed))), base)


def test_esp02_and_esp03_counts_add_up_over_disjoint_cell_slices():
    # the counts (n_active_cells and buckets) of the whole population == sum of the slices of cells
    rows = _random_cell_year(31)
    low = [r for r in rows if r[0] < 7]
    high = [r for r in rows if r[0] >= 7]
    assert low and high
    whole02 = esp02_active_cells(cell_year_df(rows)).set_index(["series", "year"])["n_active_cells"]
    parts02 = (esp02_active_cells(cell_year_df(low)).set_index(["series", "year"])["n_active_cells"]
               .add(esp02_active_cells(cell_year_df(high)).set_index(["series", "year"])["n_active_cells"],
                    fill_value=0))
    assert whole02.sort_index().tolist() == parts02.sort_index().astype("int64").tolist()
    cols = ["n_active_cells", "n_cells_1d", "n_cells_2_5d", "n_cells_6_15d", "n_cells_16plus"]
    whole = esp03_recurrence(cell_year_df(rows)).set_index(["series", "year"])[cols]
    parts = (esp03_recurrence(cell_year_df(low)).set_index(["series", "year"])[cols]
             .add(esp03_recurrence(cell_year_df(high)).set_index(["series", "year"])[cols], fill_value=0))
    assert whole.sort_index().values.tolist() == parts.sort_index().astype("int64").values.tolist()


# ------------------------------------------------------------------ ESP-03
# modis 2020: 11 cells with n_days = 1, 2, 5, 6, 15, 16, 20, 23, 30, 40, 51 (inserted out of order)
#   sum = 209 -> mean 209/11 = 19.0 ; median = 6th of 11 sorted = 16 ;
#   linear p90: position 0.9*(11-1) = 9 -> 10th value = 40 ; max 51
#   buckets: 1d {1} = 1 ; 2-5d {2, 5} = 2 ; 6-15d {6, 15} = 2 ; 16+ {16, 20, 23, 30, 40, 51} = 6 (sum 11)
# modis 2021: n_days = 4, 4 -> mean = median = p90 = 4.0, max 4, 2-5d = 2
# viirs 2020: a single cell with 7 days -> everything 7 ; 6-15d = 1
DAYS_2020 = [51, 1, 20, 6, 40, 2, 16, 30, 5, 23, 15]
CY03 = (
    [(i + 1, "modis", 2020, d) for i, d in enumerate(DAYS_2020)]
    + [(1, "modis", 2021, 4), (2, "modis", 2021, 4), (1, "viirs", 2020, 7)]
)
EXPECTED03 = [
    (G, "modis", 2020, 11, 19.0, 16.0, 40.0, 51, 1, 2, 2, 6),
    (G, "modis", 2021, 2, 4.0, 4.0, 4.0, 4, 0, 2, 0, 0),
    (G, "viirs", 2020, 1, 7.0, 7.0, 7.0, 7, 0, 0, 1, 0),
]


def test_esp03_manual_example():
    out = esp03_recurrence(cell_year_df(CY03))
    assert list(out.columns) == ESP03_COLUMNS
    assert tuples(out) == EXPECTED03
    assert _dtypes(out) == ESP03_DTYPES
    assert list(out.index) == list(range(len(out)))


def test_esp03_empty_keeps_columns_and_dtypes():
    out = esp03_recurrence(cell_year_df([]))
    assert list(out.columns) == ESP03_COLUMNS
    assert len(out) == 0
    assert _dtypes(out) == ESP03_DTYPES


@pytest.mark.parametrize("n_days, buckets", [
    (1, (1, 0, 0, 0)), (2, (0, 1, 0, 0)), (3, (0, 1, 0, 0)), (5, (0, 1, 0, 0)), (6, (0, 0, 1, 0)),
    (15, (0, 0, 1, 0)), (16, (0, 0, 0, 1)), (17, (0, 0, 0, 1)), (366, (0, 0, 0, 1)),
])
def test_esp03_bucket_boundaries_single_cell(n_days, buckets):
    # one cell with n_days: falls in a single bucket and mean = median = p90 = max = n_days (a single element)
    out = esp03_recurrence(cell_year_df([(1, "modis", 2020, n_days)]))
    assert tuples(out) == [(G, "modis", 2020, 1, float(n_days), float(n_days), float(n_days), n_days,
                            *buckets)]


def test_esp03_bucket_boundaries_all_together():
    # n_days = 1, 2, 5, 6, 15, 16 in a single table: one per boundary -> buckets 1, 2, 2, 1.
    # sum = 45 -> mean 7.5 ; median = (5+6)/2 = 5.5 ; p90: position 0.9*5 = 4.5 -> between 15 and 16 = 15.5
    days = [1, 2, 5, 6, 15, 16]
    out = esp03_recurrence(cell_year_df([(i, "modis", 2020, d) for i, d in enumerate(days)]))
    row = recs(out)[0]
    assert (row["n_active_cells"], row["max_days"]) == (6, 16)
    assert (row["n_cells_1d"], row["n_cells_2_5d"], row["n_cells_6_15d"], row["n_cells_16plus"]) == (1, 2, 2, 1)
    assert (row["mean_days"], row["median_days"]) == (7.5, 5.5)
    assert row["p90_days"] == pytest.approx(15.5, abs=1e-12)


def test_esp03_p90_is_linear_interpolation_not_nearest_rank():
    # n_days = 1, 2, 3, 4: position 0.9*3 = 2.7 -> 3 + 0.7*(4-3) = 3.7 ; mean = median = 2.5
    out = esp03_recurrence(cell_year_df([(i, "modis", 2020, i) for i in (1, 2, 3, 4)]))
    row = recs(out)[0]
    assert row["p90_days"] == pytest.approx(3.7, abs=1e-12)
    assert (row["mean_days"], row["median_days"], row["max_days"]) == (2.5, 2.5, 4)


def test_esp03_mean_differs_from_median_with_outlier():
    # n_days = 1, 1, 10: mean 4.0, median 1.0 ; p90: position 0.9*2 = 1.8 -> 1 + 0.8*9 = 8.2
    out = esp03_recurrence(cell_year_df([(1, "modis", 2020, 1), (2, "modis", 2020, 1), (3, "modis", 2020, 10)]))
    row = recs(out)[0]
    assert (row["mean_days"], row["median_days"], row["max_days"]) == (4.0, 1.0, 10)
    assert row["p90_days"] == pytest.approx(8.2, abs=1e-12)
    assert (row["n_cells_1d"], row["n_cells_2_5d"], row["n_cells_6_15d"], row["n_cells_16plus"]) == (2, 0, 1, 0)


def test_esp03_groups_are_independent_across_series_year():
    # the same cell in different series/years: each group computes only with its own rows
    rows = [(1, "modis", 2020, 2), (1, "viirs", 2020, 20), (1, "modis", 2021, 1), (2, "modis", 2020, 6)]
    out = esp03_recurrence(cell_year_df(rows))
    assert [(r["series"], r["year"], r["n_active_cells"], r["max_days"]) for r in recs(out)] == [
        ("modis", 2020, 2, 6), ("modis", 2021, 1, 1), ("viirs", 2020, 1, 20)]


def test_esp03_is_order_invariant():
    base = esp03_recurrence(cell_year_df(CY03))
    for seed in (1, 2, 3):
        pd.testing.assert_frame_equal(esp03_recurrence(cell_year_df(_shuffled(CY03, seed))), base)


# ------------------------------------------------------------------ common errors (cell_year)
def _break_missing_column(d):
    return d.drop(columns=["n_days"])


def _break_zero_days(d):
    return d.assign(n_days=d["n_days"].where(d["cell"] != 2, 0))


def _break_negative_days(d):
    return d.assign(n_days=d["n_days"].where(d["cell"] != 2, -3))


def _break_duplicate_key(d):
    return pd.concat([d, d.iloc[[0]].assign(n_days=7)], ignore_index=True)


def _break_na_cell(d):
    return d.assign(cell=d["cell"].astype("float64").where(d["cell"] != 2))


def _break_na_series(d):
    return d.assign(series=d["series"].where(d["cell"] != 2))


def _break_na_year(d):
    return d.assign(year=d["year"].astype("float64").where(d["cell"] != 2))


def _break_global_cell(d):
    return d.assign(cell=d["cell"].where(d["cell"] != 2, G))


@pytest.mark.parametrize("func", [esp02_active_cells, esp03_recurrence, esp06_interannual,
                                  esp06_cell_years_active])
@pytest.mark.parametrize("bad, match", [
    (_break_missing_column, "missing columns"),
    (_break_zero_days, "n_days"),
    (_break_negative_days, "n_days"),
    (_break_duplicate_key, "duplicate"),
    (_break_na_cell, "missing values"),
    (_break_na_series, "missing values"),
    (_break_na_year, "missing values"),
    (_break_global_cell, "negative"),
])
def test_esp_rejects_bad_cell_year(func, bad, match):
    with pytest.raises(ValueError, match=match):
        func(bad(cell_year_df(CY02)))


# ------------------------------------------------------------------ ESP-06
# Cells per series and years with a detection:
#   modis: c1 {2018, 2019, 2020}, c2 {2019}, c3 {2020, 2021}, c4 {2021}, c5 {2018}, c7 {2019, 2020}
#   combined: c1 {2020}
CY06 = [
    (1, "modis", 2018, 10), (1, "modis", 2019, 3), (1, "modis", 2020, 1),
    (2, "modis", 2019, 5),
    (3, "modis", 2020, 2), (3, "modis", 2021, 9),
    (4, "modis", 2021, 4),
    (5, "modis", 2018, 1),
    (7, "modis", 2019, 1), (7, "modis", 2020, 1),
    (1, "combined", 2020, 1),
]
# Valid years (global): modis 2017-2020 (2021 is partial: out; 2017 with no detection at all), viirs 2020
# (with no cell in cell_year). combined has no valid year.
ELIG06 = [("modis", 2017), ("modis", 2018), ("modis", 2019), ("modis", 2020), ("viirs", 2020)]
# With ELIG06 (only what is in the valid years counts):
#   modis: n_years = 4 ; valid years per cell: c1 = 3, c2 = 1, c3 = 1 (2021 out), c4 = 0 (2021 only: drops out),
#          c5 = 1, c7 = 2 -> n_cells = 5, 2+ years = 2 (c1, c7), pct = 100*2/5 = 40.0, mean = 8/5 = 1.6, max 3
#   viirs: n_years = 1, no cells -> n_cells 0 and the rest NA
#   combined: n_years = 0, n_cells = 0 (it is in cell_year but has no valid years)
EXPECTED06 = [
    (G, "combined", 0, 0, 0, None, None, None),
    (G, "modis", 4, 5, 2, 40.0, 1.6, 3),
    (G, "viirs", 1, 0, 0, None, None, None),
]
# Without eligible_years (every year present counts):
#   modis: years 2018-2021 = 4 ; c1 = 3, c2 = 1, c3 = 2, c4 = 1, c5 = 1, c7 = 2 -> n_cells 6, 2+ = 3 (c1, c3, c7),
#          pct = 50.0, mean = 10/6, max 3
#   combined: 1 year, c1 = 1 -> 1, 1, 0, 0.0, 1.0, 1
EXPECTED06_ALL_YEARS = [
    (G, "combined", 1, 1, 0, 0.0, 1.0, 1),
    (G, "modis", 4, 6, 3, 50.0, pytest.approx(10 / 6, rel=1e-12), 3),
]


def test_esp06_manual_example_with_eligible_years():
    out = esp06_interannual(cell_year_df(CY06), _eligible_df(ELIG06))
    assert list(out.columns) == ESP06_COLUMNS
    assert tuples(out) == EXPECTED06
    assert _dtypes(out) == ESP06_DTYPES
    assert list(out.index) == list(range(len(out)))


def test_esp06_manual_example_without_eligible_years_uses_all_present_years():
    out = esp06_interannual(cell_year_df(CY06))
    assert list(out.columns) == ESP06_COLUMNS
    assert tuples(out) == EXPECTED06_ALL_YEARS
    assert _dtypes(out) == ESP06_DTYPES


def test_esp06_empty_inputs_keep_columns_and_dtypes():
    for eligible in (None, _eligible_df([])):
        out = esp06_interannual(cell_year_df([]), eligible)
        assert list(out.columns) == ESP06_COLUMNS
        assert len(out) == 0
        assert _dtypes(out) == ESP06_DTYPES


def test_esp06_empty_cell_year_with_eligible_years_gives_zero_cell_rows():
    out = esp06_interannual(cell_year_df([]), _eligible_df([("modis", 2019), ("modis", 2020), ("viirs", 2020)]))
    assert tuples(out) == [(G, "modis", 2, 0, 0, None, None, None), (G, "viirs", 1, 0, 0, None, None, None)]
    assert _dtypes(out) == ESP06_DTYPES


def test_esp06_empty_eligible_years_means_no_valid_year_anywhere():
    # an empty eligible_years is different from None: no year is valid, so nobody has cells
    out = esp06_interannual(cell_year_df(CY06), _eligible_df([]))
    assert tuples(out) == [(G, "combined", 0, 0, 0, None, None, None), (G, "modis", 0, 0, 0, None, None, None)]


def test_esp06_partial_year_outside_eligible_years_does_not_count():
    # cell 1 detected in 2020 and 2021, but 2021 is partial: with only 2020 valid, the cell has 1 year
    rows = [(1, "modis", 2020, 5), (1, "modis", 2021, 5)]
    only_2020 = esp06_interannual(cell_year_df(rows), _eligible_df([("modis", 2020)]))
    assert tuples(only_2020) == [(G, "modis", 1, 1, 0, 0.0, 1.0, 1)]
    both = esp06_interannual(cell_year_df(rows), _eligible_df([("modis", 2020), ("modis", 2021)]))
    assert tuples(both) == [(G, "modis", 2, 1, 1, 100.0, 2.0, 2)]


def test_esp06_eligible_years_of_other_series_do_not_leak():
    # 2021 is valid for viirs but not for modis: the 2021 modis detection does not count
    rows = [(1, "modis", 2020, 1), (1, "modis", 2021, 1), (1, "viirs", 2021, 1)]
    elig = _eligible_df([("modis", 2020), ("viirs", 2021), ("combined", 2021)])
    out = esp06_interannual(cell_year_df(rows), elig)
    assert tuples(out) == [(G, "combined", 1, 0, 0, None, None, None),
                           (G, "modis", 1, 1, 0, 0.0, 1.0, 1), (G, "viirs", 1, 1, 0, 0.0, 1.0, 1)]


def test_esp06_cell_in_a_single_year_has_pct_zero():
    out = esp06_interannual(cell_year_df([(1, "modis", 2020, 9)]))
    assert tuples(out) == [(G, "modis", 1, 1, 0, 0.0, 1.0, 1)]


def test_esp06_pct_and_mean_non_terminating_fractions():
    # c1 {2020, 2021}, c2 {2020}, c3 {2021}: n_cells 3, 2+ = 1 -> pct = 100/3 ; mean = 4/3
    rows = [(1, "modis", 2020, 1), (1, "modis", 2021, 1), (2, "modis", 2020, 1), (3, "modis", 2021, 1)]
    row = recs(esp06_interannual(cell_year_df(rows)))[0]
    assert (row["n_years_analysed"], row["n_cells"], row["n_cells_2plus_years"], row["max_years"]) == (2, 3, 1, 2)
    assert row["pct_cells_2plus"] == pytest.approx(33.33333333333333, rel=1e-12)
    assert row["mean_years_per_cell"] == pytest.approx(1.3333333333333333, rel=1e-12)


def test_esp06_two_plus_years_means_at_least_two():
    # c1 = 3 years, c2 = 2 years, c3 = 1 year -> n_cells 3, 2+ = 2 (c1 and c2), mean = 6/3 = 2.0, max 3
    rows = [(1, "modis", 2018, 1), (1, "modis", 2019, 1), (1, "modis", 2020, 1),
            (2, "modis", 2018, 1), (2, "modis", 2019, 1), (3, "modis", 2020, 1)]
    out = esp06_interannual(cell_year_df(rows))
    assert tuples(out) == [(G, "modis", 3, 3, 2, pytest.approx(66.66666666666667, rel=1e-12), 2.0, 3)]


def test_esp06_is_order_invariant():
    base = esp06_interannual(cell_year_df(CY06), _eligible_df(ELIG06))
    for seed in (1, 2, 3):
        out = esp06_interannual(cell_year_df(_shuffled(CY06, seed)), _eligible_df(_shuffled(ELIG06, seed)))
        pd.testing.assert_frame_equal(out, base)


@pytest.mark.parametrize("func", [esp06_interannual, esp06_cell_years_active])
@pytest.mark.parametrize("bad, match", [
    (lambda e: e.drop(columns=["year"]), "missing columns"),
    (lambda e: e.drop(columns=["series"]), "missing columns"),
    (lambda e: pd.concat([e, e.iloc[[0]]], ignore_index=True), "duplicate"),
    (lambda e: e.assign(series=e["series"].where(e["year"] != 2018)), "missing values"),
    (lambda e: e.assign(year=e["year"].astype("float64").where(e["year"] != 2018)), "missing values"),
])
def test_esp06_rejects_bad_eligible_years(func, bad, match):
    with pytest.raises(ValueError, match=match):
        func(cell_year_df(CY06), bad(_eligible_df(ELIG06)))


def test_esp06_old_country_column_in_eligible_years_is_not_accepted_as_key():
    # eligible_years no longer carries country: a df with (country, series, year) has the (series, year) group
    # repeated per country and raises a duplicate-key error, instead of being read silently
    old = pd.DataFrame([("ES", "modis", 2020), ("PT", "modis", 2020)], columns=["country", "series", "year"])
    with pytest.raises(ValueError, match="duplicate"):
        esp06_interannual(cell_year_df(CY06), old)


# ------------------------------------------------------------------ ESP-06 per cell
# With ELIG06 (n_years_valid: modis 4): c1 = 3, c2 = 1, c3 = 1, c5 = 1, c7 = 2 ; c4 (2021 only) does not appear ;
# combined c1 has no valid years -> does not appear ; viirs has no cells.
EXPECTED06_CELL = [(1, "modis", 3, 4), (2, "modis", 1, 4), (3, "modis", 1, 4), (5, "modis", 1, 4),
                   (7, "modis", 2, 4)]
# Without eligible_years: modis n_valid = 4 (2018-2021), combined 1 (2020)
EXPECTED06_CELL_ALL_YEARS = [(1, "combined", 1, 1), (1, "modis", 3, 4), (2, "modis", 1, 4),
                             (3, "modis", 2, 4), (4, "modis", 1, 4), (5, "modis", 1, 4), (7, "modis", 2, 4)]


def test_esp06_cell_years_active_manual_example():
    out = esp06_cell_years_active(cell_year_df(CY06), _eligible_df(ELIG06))
    assert list(out.columns) == ESP06_CELL_COLUMNS
    assert tuples(out) == EXPECTED06_CELL
    assert _dtypes(out) == ESP06_CELL_DTYPES
    assert list(out.index) == list(range(len(out)))


def test_esp06_cell_years_active_without_eligible_years():
    out = esp06_cell_years_active(cell_year_df(CY06))
    assert tuples(out) == EXPECTED06_CELL_ALL_YEARS
    assert _dtypes(out) == ESP06_CELL_DTYPES


def test_esp06_cell_years_active_is_sparse_and_bounded():
    out = esp06_cell_years_active(cell_year_df(CY06), _eligible_df(ELIG06))
    assert (out["n_years_active"] >= 1).all()                       # only cells with valid activity
    assert (out["n_years_active"] <= out["n_years_valid"]).all()
    assert not out.duplicated(["cell", "series"]).any()
    assert 4 not in set(out["cell"])                                # c4: 2021 only (invalid year)


def test_esp06_cell_years_active_empty_cases_keep_columns_and_dtypes():
    for cy, eligible in ((cell_year_df([]), None), (cell_year_df([]), _eligible_df([("modis", 2020)])),
                         (cell_year_df(CY06), _eligible_df([]))):
        out = esp06_cell_years_active(cy, eligible)
        assert list(out.columns) == ESP06_CELL_COLUMNS
        assert len(out) == 0
        assert _dtypes(out) == ESP06_CELL_DTYPES


def test_esp06_cell_years_active_is_order_invariant():
    base = esp06_cell_years_active(cell_year_df(CY06), _eligible_df(ELIG06))
    for seed in (1, 2, 3):
        out = esp06_cell_years_active(cell_year_df(_shuffled(CY06, seed)), _eligible_df(_shuffled(ELIG06, seed)))
        pd.testing.assert_frame_equal(out, base)


# ------------------------------------------------------------------ pure-Python oracles + invariants
def _random_cell_year(seed, n=300):
    """Random (cell, series, year, n_days) rows with no repeated keys."""
    rng = random.Random(seed)
    seen = {}
    for _ in range(n):
        key = (rng.randint(0, 14), rng.choice(["modis", "viirs", "combined"]), rng.randint(2016, 2021))
        seen[key] = rng.choice([1, 1, 2, 3, 5, 6, 9, 15, 16, 17, 40, 120, 366])
    return [(*k, v) for k, v in seen.items()]


def _percentile_linear(values, q):
    """Linear percentile in pure Python (position q/100*(n-1) with interpolation)."""
    v = sorted(values)
    pos = q / 100 * (len(v) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_esp02_esp03_match_pure_python_oracle_and_invariants(seed):
    rows = _random_cell_year(seed)
    groups = {}                                   # (series, year) -> list of n_days
    for _cell, series, year, n_days in rows:
        groups.setdefault((series, year), []).append(n_days)
    out02 = esp02_active_cells(cell_year_df(rows))
    out03 = esp03_recurrence(cell_year_df(_shuffled(rows, seed)))
    assert tuples(out02) == sorted((G, *k, len(v)) for k, v in groups.items())
    assert [(r["cell"], r["series"], r["year"]) for r in recs(out03)] == sorted((G, *k) for k in groups)
    for r in recs(out03):
        vals = groups[(r["series"], r["year"])]
        assert r["n_active_cells"] == len(vals)
        assert r["max_days"] == max(vals)
        assert r["mean_days"] == pytest.approx(statistics.mean(vals), rel=1e-12)
        assert r["median_days"] == pytest.approx(statistics.median(vals), rel=1e-12)
        assert r["p90_days"] == pytest.approx(_percentile_linear(vals, 90), rel=1e-12)
        assert (r["n_cells_1d"], r["n_cells_2_5d"], r["n_cells_6_15d"], r["n_cells_16plus"]) == (
            sum(1 for d in vals if d == 1), sum(1 for d in vals if 2 <= d <= 5),
            sum(1 for d in vals if 6 <= d <= 15), sum(1 for d in vals if d >= 16))
        # invariantes
        assert r["n_cells_1d"] + r["n_cells_2_5d"] + r["n_cells_6_15d"] + r["n_cells_16plus"] == r["n_active_cells"]
        assert 1 <= r["median_days"] <= r["p90_days"] <= r["max_days"]
        assert 1 <= r["mean_days"] <= r["max_days"]
    assert out02["n_active_cells"].tolist() == out03["n_active_cells"].tolist()


@pytest.mark.parametrize("seed", [21, 22, 23])
@pytest.mark.parametrize("use_eligible", [False, True])
def test_esp06_matches_pure_python_oracle_and_invariants(seed, use_eligible):
    rows = _random_cell_year(seed)
    rng = random.Random(seed + 100)
    present = {s for _c, s, *_ in rows}
    elig = sorted({(s, y) for s in sorted(present | {"extra"}) for y in range(2015, 2023)
                   if rng.random() < 0.6})
    years_by_cell = {}                            # (series, cell) -> years with a detection
    for cell, series, year, _n in rows:
        years_by_cell.setdefault((series, cell), set()).add(year)
    valid_years = {}                              # series -> valid years
    if use_eligible:
        for s, y in elig:
            valid_years.setdefault(s, set()).add(y)
        group_keys = set(valid_years) | present
        cy, ey = cell_year_df(_shuffled(rows, seed)), _eligible_df(_shuffled(elig, seed))
    else:
        for _cell, s, y, _n in rows:
            valid_years.setdefault(s, set()).add(y)
        group_keys = set(valid_years)
        cy, ey = cell_year_df(rows), None
    out = esp06_interannual(cy, ey)
    expected = []
    for key in sorted(group_keys):
        per_cell = [len(ys & valid_years.get(key, set())) for (s, _cell), ys in years_by_cell.items() if s == key]
        per_cell = [k for k in per_cell if k >= 1]
        n_cells = len(per_cell)
        n2 = sum(1 for k in per_cell if k >= 2)
        expected.append((G, key, len(valid_years.get(key, set())), n_cells, n2,
                         None if n_cells == 0 else 100 * n2 / n_cells,
                         None if n_cells == 0 else sum(per_cell) / n_cells,
                         None if n_cells == 0 else max(per_cell)))
    got = tuples(out)
    assert [g[:5] for g in got] == [e[:5] for e in expected]
    assert [g[7] for g in got] == [e[7] for e in expected]
    for g, e in zip(got, expected):
        for i in (5, 6):
            assert (g[i] is None) == (e[i] is None)
            if e[i] is not None:
                assert g[i] == pytest.approx(e[i], rel=1e-12)
        assert g[4] <= g[3]                         # 2+ years never exceeds the cells
        assert g[7] is None or g[7] <= g[2]         # max_years never exceeds the years analyzed

    # consistency with the per-cell version: the population statistics come from the per-cell table
    per = esp06_cell_years_active(cy, ey)
    for g in got:
        sub = per[per["series"] == g[1]]
        assert len(sub) == g[3]                                               # n_cells
        assert int((sub["n_years_active"] >= 2).sum()) == g[4]                # n_cells_2plus_years
        if g[3]:
            assert sub["n_years_active"].max() == g[7]                        # max_years
            assert sub["n_years_active"].mean() == pytest.approx(g[6], rel=1e-12)
            assert (sub["n_years_valid"] == g[2]).all()                       # n_years_analysed
