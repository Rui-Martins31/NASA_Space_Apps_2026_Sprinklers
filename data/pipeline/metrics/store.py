"""Writing and reading of the metric tables, one table (Parquet folder) per metric.

Replaces the notebooks' `atomic_write(table, METRICS/<name>.parquet)`. Each per-cell
table carries the columns `ilat, ilon, lat, lon, lat_band` (derived from `cell`), and is sorted by
(ilat, ilon) and partitioned by `series` and `lat_band`, so that the backend (DuckDB) only reads the bands
that a circle (lat, lon, radius) touches. The global rows use `cell == GLOBAL_CELL` (-1).

Sinks (`Sink`): `ParquetSink` (Parquet folders; Drive or the backend's disk) and `MemorySink` (tests).
No network or Drive access: the notebook chooses the `ParquetSink` `root`.
"""
from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .common import GLOBAL_CELL, GRID_DEG, cell_center, cell_to_ids, lat_band

CELL_COLUMNS = ["ilat", "ilon", "lat", "lon", "lat_band"]
RUNS_NAME = "_runs"
RUNS_COLUMNS = ["lote", "run_utc", "grid_deg", "commit", "params", "tables"]


# ------------------------------------------------------------------ cell columns
def add_cell_columns(df: pd.DataFrame, grid_deg: float = GRID_DEG, cell_col: str = "cell") -> pd.DataFrame:
    """Return a copy of `df` with `ilat, ilon, lat, lon, lat_band` computed from `cell`.
    Rows with `cell == GLOBAL_CELL` get NA in these columns (and the dtype becomes nullable).
    Raises ValueError if `cell` does not exist or has values outside the grid (other than -1)."""
    if cell_col not in df.columns:
        raise ValueError(f"column '{cell_col}' missing from the DataFrame")
    out = df.copy()
    cell = out[cell_col].to_numpy(dtype="int64")
    is_global = cell == GLOBAL_CELL
    real = cell[~is_global]
    ilat_r, ilon_r = cell_to_ids(real, grid_deg)
    lat_r, lon_r = cell_center(real, grid_deg)
    band_r = lat_band(ilat_r, grid_deg)
    if is_global.any():
        def _fill(values, dtype):
            col = pd.array([pd.NA] * len(out), dtype=dtype)
            col[~is_global] = values
            return col
        out["ilat"] = _fill(ilat_r, "Int32")
        out["ilon"] = _fill(ilon_r, "Int32")
        out["lat"] = _fill(lat_r, "Float64")
        out["lon"] = _fill(lon_r, "Float64")
        out["lat_band"] = _fill(band_r, "Int8")
    else:
        out["ilat"] = ilat_r.astype("int32")
        out["ilon"] = ilon_r.astype("int32")
        out["lat"] = lat_r
        out["lon"] = lon_r
        out["lat_band"] = band_r.astype("int8")
    cols = [cell_col] + CELL_COLUMNS
    return out[cols + [c for c in out.columns if c not in cols]]


def prepare_table(df: pd.DataFrame, grid_deg: float = GRID_DEG, sort_by=None) -> pd.DataFrame:
    """Table ready to save: cell columns (if there is a `cell`) and sorted by (ilat, ilon)
    followed by `sort_by` (the remaining key columns). Without `cell` it only sorts by `sort_by`."""
    out = add_cell_columns(df, grid_deg) if "cell" in df.columns else df.copy()
    keys = (["ilat", "ilon"] if "cell" in out.columns else []) + [c for c in (sort_by or []) if c in out.columns]
    if keys:
        out = out.sort_values(keys, kind="mergesort", na_position="first")
    return out.reset_index(drop=True)


def default_partitions(df: pd.DataFrame) -> list[str]:
    """`series` and `lat_band` when they exist. `lat_band` is dropped if there are global rows (NA)."""
    cols = []
    if "series" in df.columns:
        cols.append("series")
    if "lat_band" in df.columns and not df["lat_band"].isna().any():
        cols.append("lat_band")
    return cols


# ------------------------------------------------------------------ sinks
class Sink:
    """Minimal interface: write a whole table, read it, and tell whether it exists."""

    def write(self, name: str, df: pd.DataFrame, partition_cols=()) -> None:
        raise NotImplementedError

    def read(self, name: str, columns=None, filters=None) -> pd.DataFrame:
        raise NotImplementedError

    def exists(self, name: str) -> bool:
        raise NotImplementedError

    def names(self) -> list[str]:
        raise NotImplementedError


def _apply_filters(df: pd.DataFrame, filters) -> pd.DataFrame:
    """filters = [(column, op, value), ...] combined with AND; ops: ==, !=, <, <=, >, >=, in."""
    ops = {"==": lambda s, v: s == v, "!=": lambda s, v: s != v, "<": lambda s, v: s < v,
           "<=": lambda s, v: s <= v, ">": lambda s, v: s > v, ">=": lambda s, v: s >= v,
           "in": lambda s, v: s.isin([v] if isinstance(v, str) else list(v))}
    for col, op, value in filters or []:
        if op not in ops:
            raise ValueError(f"unknown filter operator: {op}")
        df = df[ops[op](df[col], value).to_numpy(dtype=bool, na_value=False)]
    return df


class MemorySink(Sink):
    """Keeps the tables in memory (tests). `partitions[name]` records the partition columns."""

    def __init__(self):
        self.tables: dict[str, pd.DataFrame] = {}
        self.partitions: dict[str, tuple] = {}

    def write(self, name, df, partition_cols=()):
        self.tables[name] = df.copy().reset_index(drop=True)
        self.partitions[name] = tuple(partition_cols)

    def read(self, name, columns=None, filters=None):
        if name not in self.tables:
            raise FileNotFoundError(f"table '{name}' does not exist")
        df = _apply_filters(self.tables[name], filters)
        return (df[list(columns)] if columns else df).copy().reset_index(drop=True)

    def exists(self, name):
        return name in self.tables

    def names(self):
        return sorted(self.tables)


class ParquetSink(Sink):
    """One Parquet folder per table in `root/<name>/`. Publishing writes to `<name>.tmp/` and
    swaps the folder at the end (like the old `atomic_write`): a table is never left half written."""

    def __init__(self, root):
        self.root = Path(root)

    def path(self, name: str) -> Path:
        return self.root / name

    def _publish(self, tmp: Path, name: str) -> None:
        final, old = self.path(name), self.root / f"{name}.old"
        if old.exists():
            if not final.exists():
                old.replace(final)
            else:
                shutil.rmtree(old)
        if final.exists():
            final.replace(old)
        try:
            for attempt in range(20):
                try:
                    tmp.replace(final)
                    break
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.5)
        except BaseException:
            if old.exists() and not final.exists():
                old.replace(final)
            raise
        if old.exists():
            shutil.rmtree(old)

    def write(self, name, df, partition_cols=()):
        import pyarrow as pa
        import pyarrow.parquet as pq
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f"{name}.tmp"
        if tmp.exists():
            shutil.rmtree(tmp)
        table = pa.Table.from_pandas(df.reset_index(drop=True), preserve_index=False)
        if partition_cols and len(df):
            pq.write_to_dataset(table, tmp, partition_cols=list(partition_cols), compression="zstd")
        else:
            tmp.mkdir(parents=True)
            pq.write_table(table, tmp / "part-0.parquet", compression="zstd")
        self._publish(tmp, name)

    def write_from_parquet(self, name, source, order_by=("ilat", "ilon"), partition_cols=(),
                           temp_directory=None, memory_limit=None):
        """Consolidate many small Parquet files (e.g. per-year caches) into a sorted and
        partitioned table, with DuckDB, which sorts and writes out of memory (free Colab).
        `source` is a file pattern (e.g. '/content/.../_partial/*.parquet') or an
        explicit list of files. Without `partition_cols` the table is a single file
        `part-0.parquet` inside the folder, as in `write`. `temp_directory` (fast local folder,
        e.g. `/content/duckdb_tmp` on Colab) and `memory_limit` (e.g. '8GB') control where and
        when DuckDB spills to disk while sorting tables larger than memory."""
        import duckdb
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f"{name}.tmp"
        if tmp.exists():
            shutil.rmtree(tmp)

        def q(path) -> str:
            return str(path).replace("\\", "/").replace("'", "''")

        if isinstance(source, (list, tuple)):
            if not source:
                raise ValueError("empty file list")
            src = "[" + ", ".join(f"'{q(p)}'" for p in source) + "]"
        else:
            src = f"'{q(source)}'"
        order = f" ORDER BY {', '.join(order_by)}" if order_by else ""
        con = duckdb.connect()
        try:
            if temp_directory:
                Path(temp_directory).mkdir(parents=True, exist_ok=True)
                con.execute(f"SET temp_directory = '{q(Path(temp_directory).as_posix())}'")
            if memory_limit:
                con.execute(f"SET memory_limit = '{str(memory_limit).replace(chr(39), '')}'")
            if partition_cols:
                target, opts = tmp, f", PARTITION_BY ({', '.join(partition_cols)}), OVERWRITE_OR_IGNORE"
            else:
                tmp.mkdir(parents=True)
                target, opts = tmp / "part-0.parquet", ""
            try:
                con.execute(f"COPY (SELECT * FROM read_parquet({src}, union_by_name=true){order}) "
                            f"TO '{q(target.as_posix())}' (FORMAT PARQUET, COMPRESSION zstd{opts})")
            except Exception:
                if tmp.exists():
                    shutil.rmtree(tmp)
                raise
        finally:
            con.close()
        if not tmp.exists():
            raise ValueError(f"no file found for '{source}'")
        self._publish(tmp, name)

    def read(self, name, columns=None, filters=None):
        p = self.path(name)
        if not p.exists():
            raise FileNotFoundError(f"table '{name}' does not exist in {self.root}")
        df = pd.read_parquet(p, columns=list(columns) if columns else None)
        for c in df.columns:  # partition columns come back as categoricals
            if isinstance(df[c].dtype, pd.CategoricalDtype):
                df[c] = df[c].astype(df[c].cat.categories.dtype)
        return _apply_filters(df, filters).reset_index(drop=True)

    def exists(self, name):
        return self.path(name).is_dir() and not name.endswith((".tmp", ".old"))

    def names(self):
        if not self.root.exists():
            return []
        return sorted(p.name for p in self.root.iterdir()
                      if p.is_dir() and not p.name.endswith((".tmp", ".old")) and not p.name.startswith("_partial"))


# ------------------------------------------------------------------ API for the notebooks
def stats_source(name: str, grid_deg: float, stats_grid_deg: float) -> str:
    """Name of the L1 table the statistics read from. With `stats_grid_deg == grid_deg` it is the
    table itself (`l1_cal_monthly`); with a coarser grid it is `l1_stats_cal_monthly`."""
    if stats_grid_deg == grid_deg:
        return name
    if not name.startswith("l1_"):
        raise ValueError(f"only l1_* tables have a statistics-grid version: {name}")
    return "l1_stats_" + name[len("l1_"):]



def write_table(sink: Sink, name: str, df: pd.DataFrame, *, grid_deg: float = GRID_DEG,
                sort_by=None, partition_by=None) -> pd.DataFrame:
    """Prepare (cell columns, sorting) and save the table `name`. Returns the saved table.
    `partition_by=None` uses `series` and `lat_band` when they exist."""
    out = prepare_table(df, grid_deg, sort_by)
    sink.write(name, out, default_partitions(out) if partition_by is None else list(partition_by))
    return out


def read_table(sink: Sink, name: str, columns=None, filters=None) -> pd.DataFrame:
    """Read a table saved by `write_table` (the partition columns come back as normal columns)."""
    return sink.read(name, columns=columns, filters=filters)


def write_run(sink: Sink, lote: str, *, params: dict, tables: dict, commit: str = "unknown",
              grid_deg: float = GRID_DEG, run_utc: str | None = None) -> pd.DataFrame:
    """Record the run in `_runs` (replaces `_log_loteN.csv` and `_params_loteN.json`).
    It is written AFTER all the tables: a run that stops halfway is not recorded.
    `tables` = {name: n_rows}. Replaces the previous row of the same `lote`."""
    row = pd.DataFrame([{
        "lote": lote,
        "run_utc": run_utc or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "grid_deg": float(grid_deg),
        "commit": commit,
        "params": json.dumps(params, sort_keys=True, default=str),
        "tables": json.dumps({k: int(v) for k, v in sorted(tables.items())}),
    }], columns=RUNS_COLUMNS)
    if sink.exists(RUNS_NAME):
        prev = sink.read(RUNS_NAME)
        row = pd.concat([prev[prev["lote"] != lote], row], ignore_index=True)
    row = row.sort_values("lote").reset_index(drop=True)
    sink.write(RUNS_NAME, row, ())
    return row
