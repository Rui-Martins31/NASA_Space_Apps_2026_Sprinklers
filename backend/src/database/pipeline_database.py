"""Read the pipeline's published, partitioned Parquet tables with DuckDB."""
import calendar
import os
from datetime import datetime
from pathlib import Path

import duckdb


class DataUnavailable(Exception):
    """The requested result cannot be supported by the published data."""


class PipelineDatabase:
    # Statistics that can be obtained from additive monthly or daily cell-days.
    supported = {"calendar", "cal_01", "cal_02", "cal_03", "cal_04", "cal_05",
                 "cal_06", "cal_07", "cal_08", "cal_10", "cal_11",
                 "esp_01", "esp_02", "esp_03", "esp_06"}

    def __init__(self, root=None):
        self.root = Path(root or os.environ.get("METRICS_DIR", Path(__file__).resolve().parents[3] / "data" / "metrics"))
        for table in ("l1_cal_monthly", "l1_meta_month_validity"):
            self._path(table)
        if not (self.root / "_runs").is_dir():
            raise FileNotFoundError("missing _runs: the pipeline has not recorded a completed run")
        runs = self._query("SELECT lote FROM read_parquet(?) WHERE lote = 'lote1'", [self._path('_runs')])
        if not runs:
            raise ValueError("lote1 has not completed; refusing incomplete data")

    def _path(self, table):
        folder = self.root / table
        if not folder.is_dir() or not next(folder.rglob("*.parquet"), None):
            raise FileNotFoundError(f"missing Parquet table: {folder}")
        return (folder / "**" / "*.parquet").as_posix()

    def _query(self, sql, params):
        with duckdb.connect() as con:
            result = con.execute(sql, params)
            names = [column[0] for column in result.description]
            return [dict(zip(names, row)) for row in result.fetchall()]

    def check_feature(self, feature, query):
        if feature not in self.supported:
            raise DataUnavailable(f"{feature}: unavailable for real data; required observations or scientifically valid area aggregation are not connected")
        self._check_months((query['date_time_from'].year, query['date_time_from'].month),
                           (query['date_time_to'].year, query['date_time_to'].month))

    def _check_months(self, first, last):
        path = self._path("l1_meta_month_validity")
        rows = self._query("SELECT year, month, partial, n_unknown_days FROM read_parquet(?, hive_partitioning=true) WHERE series = 'combined'", [path])
        valid = {(int(r['year']), int(r['month'])) for r in rows if not r['partial'] and r['n_unknown_days'] == 0}
        y, m = first
        while (y, m) <= last:
            if (y, m) not in valid:
                raise DataUnavailable(f"combined series has missing, partial or unknown coverage in {y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    @staticmethod
    def _box(box):
        lon = "lon BETWEEN ? AND ?" if box['lon_min'] <= box['lon_max'] else "(lon >= ? OR lon <= ?)"
        return f"lat BETWEEN ? AND ? AND {lon}", [box['lat_min'], box['lat_max'], box['lon_min'], box['lon_max']]

    def chunk_counts(self, box, first_month, last_month):
        self._check_months(first_month, last_month)
        where, bounds = self._box(box)
        return self._query(f"SELECT lat, lon, year, month, cell_days AS count FROM read_parquet(?, hive_partitioning=true) WHERE series = 'combined' AND {where} AND year * 100 + month BETWEEN ? AND ?", [self._path('l1_cal_monthly'), *bounds, first_month[0]*100+first_month[1], last_month[0]*100+last_month[1]])

    def chunk_metrics(self, metric, box, date_time_from, date_time_to):
        if metric != 'cal_02':
            raise DataUnavailable(f"{metric}: unavailable for real data")
        try:
            path = self._path('l1_cal_daily')
        except FileNotFoundError as exc:
            raise DataUnavailable(str(exc)) from exc
        where, bounds = self._box(box)
        return self._query(f"SELECT lat, lon, CAST(date AS DATE) AS date, 1 AS value FROM read_parquet(?, hive_partitioning=true) WHERE {where} AND (in_modis OR in_viirs) AND CAST(date AS DATE) BETWEEN ? AND ?", [path, *bounds, date_time_from.date(), date_time_to.date()])

    def data_range(self):
        rows = self._query("SELECT year, month FROM read_parquet(?, hive_partitioning=true) WHERE series = 'combined' AND NOT partial AND n_unknown_days = 0 ORDER BY year, month", [self._path('l1_meta_month_validity')])
        if not rows:
            raise DataUnavailable("no complete coverage")
        a, b = rows[0], rows[-1]
        return (datetime(a['year'], a['month'], 1), datetime(b['year'], b['month'], calendar.monthrange(b['year'], b['month'])[1], 23, 59, 59))

    def hotspots(self, *args):
        raise DataUnavailable("individual detections are not present in the published metrics")

    def chunk_means(self, *args):
        raise DataUnavailable("historical reference series are not connected")
