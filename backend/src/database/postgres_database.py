"""Read the published metrics from the hosted PostgreSQL-compatible database (TiDB).

The tables are filled once by data/pipeline/scripts/import_modis_postgres.py; this class only reads them.
"""

import calendar
from datetime import date, datetime

import psycopg
from psycopg.rows import dict_row

from .. import config
from . import DataUnavailable


def _month_key(year_month):
    year, month = year_month
    return year * 100 + month


class PostgresDatabase:
    series = config.DATA_SERIES
    tables = config.POSTGRES_TABLES

    def __init__(self, url=None):
        self.url = url or config.DATABASE_URL
        if not self.url:
            raise ValueError("DATABASE_URL is required for the hosted database")
        rows = self._query(f"SELECT completed FROM {self.tables['publication']} WHERE id = 1")
        if not rows or not rows[0]["completed"]:
            raise DataUnavailable(config.ERROR_IMPORT_INCOMPLETE.format(series=self.series))

    def _query(self, sql, params=()):
        """Run sql (parameters written %s); return the rows as dicts."""
        with psycopg.connect(self.url, row_factory=dict_row) as con:
            with con.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()

    def check_feature(self, feature, query):
        if feature not in config.REAL_DATA_FEATURES:
            raise DataUnavailable(config.ERROR_FEATURE_NO_REAL_DATA.format(feature=feature))
        self._check_months((query["date_time_from"].year, query["date_time_from"].month),
                           (query["date_time_to"].year, query["date_time_to"].month))

    def _check_months(self, first, last):
        """Refuse a period with a month of missing or partial coverage: no data there is not zero fires."""
        rows = self._query(
            f"SELECT year, month FROM {self.tables['month_validity']} "
            "WHERE NOT partial AND n_unknown_days = 0 AND year * 100 + month BETWEEN %s AND %s",
            (_month_key(first), _month_key(last)))
        valid = {(r["year"], r["month"]) for r in rows}
        year, month = first
        while (year, month) <= last:
            if (year, month) not in valid:
                raise DataUnavailable(config.ERROR_MONTH_COVERAGE.format(series=self.series, year=year, month=month))
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)

    @staticmethod
    def _box(box):
        """WHERE clause and parameters of a lat/lon box; lon_min > lon_max wraps around 180°."""
        lon = "lon BETWEEN %s AND %s" if box["lon_min"] <= box["lon_max"] else "(lon >= %s OR lon <= %s)"
        return f"lat BETWEEN %s AND %s AND {lon}", (box["lat_min"], box["lat_max"], box["lon_min"], box["lon_max"])

    def chunk_counts(self, box, first_month, last_month):
        self._check_months(first_month, last_month)
        where, bounds = self._box(box)
        return self._query(
            "SELECT lat, lon, CAST(EXTRACT(YEAR FROM date) AS INTEGER) AS year, "
            "CAST(EXTRACT(MONTH FROM date) AS INTEGER) AS month, COUNT(*) AS count "
            f"FROM {self.tables['daily']} WHERE {where} AND date BETWEEN %s AND %s "
            "GROUP BY 1, 2, 3, 4",
            (*bounds, date(*first_month, 1), date(*last_month, calendar.monthrange(*last_month)[1])))

    def chunk_metrics(self, metric, box, date_time_from, date_time_to):
        if metric != "cal_02":
            raise DataUnavailable(config.ERROR_METRIC_NO_REAL_DATA.format(metric=metric))
        where, bounds = self._box(box)
        return self._query(
            f"SELECT lat, lon, date, 1 AS value FROM {self.tables['daily']} "
            f"WHERE {where} AND date BETWEEN %s AND %s",
            (*bounds, date_time_from.date(), date_time_to.date()))

    def data_range(self):
        rows = self._query(
            "SELECT min(year * 100 + month) AS first, max(year * 100 + month) AS last "
            f"FROM {self.tables['month_validity']} WHERE NOT partial AND n_unknown_days = 0")
        first, last = rows[0]["first"], rows[0]["last"]
        if first is None:
            raise DataUnavailable(config.ERROR_NO_COVERAGE.format(series=self.series))
        first_year, first_month = divmod(first, 100)
        last_year, last_month = divmod(last, 100)
        last_day = calendar.monthrange(last_year, last_month)[1]
        return (datetime(first_year, first_month, 1),
                datetime(last_year, last_month, last_day, 23, 59, 59))

    def hotspots(self, *args):
        raise DataUnavailable(config.ERROR_NO_HOTSPOTS)

    def chunk_means(self, *args):
        raise DataUnavailable(config.ERROR_NO_MEANS)
