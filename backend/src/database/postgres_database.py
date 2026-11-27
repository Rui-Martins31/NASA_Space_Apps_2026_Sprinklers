"""Read published MODIS cell-day metrics from a hosted PostgreSQL database."""

import calendar
import os
from datetime import datetime

import psycopg
from psycopg.rows import dict_row

from .pipeline_database import DataUnavailable


class PostgresDatabase:
    supported = {"calendar", "cal_01", "cal_02", "cal_03", "cal_04", "cal_05",
                 "cal_06", "cal_07", "cal_08", "cal_10", "cal_11",
                 "esp_01", "esp_02", "esp_03", "esp_06"}

    def __init__(self, url=None):
        self.url = url or os.environ.get("DATABASE_URL")
        if not self.url:
            raise ValueError("DATABASE_URL is required for hosted PostgreSQL")
        row = self._query("SELECT completed, start_month, end_month FROM modis_publication WHERE id = 1")
        if not row or not row[0]["completed"]:
            raise DataUnavailable("MODIS database import has not completed")

    def _query(self, sql, params=()):
        with psycopg.connect(self.url, row_factory=dict_row) as con:
            with con.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()

    def check_feature(self, feature, query):
        if feature not in self.supported:
            raise DataUnavailable(f"{feature}: unavailable for real data; required observations or scientifically valid area aggregation are not connected")
        self._check_months((query["date_time_from"].year, query["date_time_from"].month),
                           (query["date_time_to"].year, query["date_time_to"].month))

    def _check_months(self, first, last):
        rows = self._query("SELECT year, month FROM modis_month_validity WHERE NOT partial AND n_unknown_days = 0 AND year * 100 + month BETWEEN %s AND %s",
                           (first[0] * 100 + first[1], last[0] * 100 + last[1]))
        valid = {(r["year"], r["month"]) for r in rows}
        year, month = first
        while (year, month) <= last:
            if (year, month) not in valid:
                raise DataUnavailable(f"MODIS has missing, partial or unknown coverage in {year:04d}-{month:02d}")
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)

    @staticmethod
    def _box(box):
        lon = "lon BETWEEN %s AND %s" if box["lon_min"] <= box["lon_max"] else "(lon >= %s OR lon <= %s)"
        return f"lat BETWEEN %s AND %s AND {lon}", (box["lat_min"], box["lat_max"], box["lon_min"], box["lon_max"])

    def chunk_counts(self, box, first_month, last_month):
        self._check_months(first_month, last_month)
        where, bounds = self._box(box)
        return self._query(f"SELECT lat, lon, year, month, cell_days AS count FROM modis_monthly WHERE {where} AND month_key BETWEEN %s AND %s",
                           (*bounds, first_month[0] * 100 + first_month[1], last_month[0] * 100 + last_month[1]))

    def chunk_metrics(self, metric, box, date_time_from, date_time_to):
        if metric != "cal_02":
            raise DataUnavailable(f"{metric}: unavailable for real data")
        where, bounds = self._box(box)
        return self._query(f"SELECT lat, lon, date, 1 AS value FROM modis_daily WHERE {where} AND date BETWEEN %s AND %s",
                           (*bounds, date_time_from.date(), date_time_to.date()))

    def data_range(self):
        rows = self._query("SELECT min(year * 100 + month) AS first, max(year * 100 + month) AS last FROM modis_month_validity WHERE NOT partial AND n_unknown_days = 0")
        first, last = rows[0]["first"], rows[0]["last"]
        if first is None:
            raise DataUnavailable("no complete MODIS coverage")
        fy, fm = divmod(first, 100)
        ly, lm = divmod(last, 100)
        return datetime(fy, fm, 1), datetime(ly, lm, calendar.monthrange(ly, lm)[1], 23, 59, 59)

    def hotspots(self, *args):
        raise DataUnavailable("individual detections are not present in the published metrics")

    def chunk_means(self, *args):
        raise DataUnavailable("historical reference series are not connected")
