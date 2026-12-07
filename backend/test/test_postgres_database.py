"""PostgresDatabase's queries and checks, run against an in-memory DuckDB holding the same tables.

Only the connection is replaced: the SQL, the coverage check and the 503s are the
real ones. What this cannot catch is SQL that DuckDB accepts but TiDB does not;
that is only checked against the live database.
"""

import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import create_app
from src import config
from src.database import DataUnavailable
from src.database.postgres_database import PostgresDatabase

TABLES = config.POSTGRES_TABLES


class DuckDBStandIn(PostgresDatabase):
    """PostgresDatabase answering from a DuckDB connection instead of psycopg."""

    def __init__(self, con):
        self.con = con
        super().__init__(url="duckdb-stand-in")

    def _query(self, sql, params=()):
        result = self.con.execute(sql.replace("%s", "?"), list(params))
        names = [column[0] for column in result.description]
        return [dict(zip(names, row)) for row in result.fetchall()]


def published_tables(completed=True):
    """The tables data/pipeline/scripts/import_modis_postgres.py creates, holding January 2020 only."""
    con = duckdb.connect()
    con.execute(f"CREATE TABLE {TABLES['publication']} AS SELECT 1 AS id, {completed} AS completed")
    con.execute(f"CREATE TABLE {TABLES['month_validity']} AS "
                "SELECT 2020 AS year, 1 AS month, false AS partial, 0 AS n_unknown_days")
    # Two chunks either side of the 180° meridian.
    con.execute(f"CREATE TABLE {TABLES['monthly']} AS "
                "SELECT 0.0 AS lat, 179.9 AS lon, 2020 AS year, 1 AS month, 202001 AS month_key, 3 AS cell_days "
                "UNION ALL SELECT 0.0, -179.9, 2020, 1, 202001, 4")
    return con


class PostgresDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.db = DuckDBStandIn(published_tables())
        self.client = create_app(self.db).test_client()
        self.body = {"lat": 0, "lon": 180, "radius": 50,
                     "date_time_from": "2020-01-01", "date_time_to": "2020-01-31"}

    def post(self, name, **changes):
        return self.client.post("/api/" + name, json={**self.body, **changes, "feature": name})

    def test_counts_chunks_on_both_sides_of_the_antimeridian(self):
        self.assertEqual(self.post("calendar").json["calendar"][0]["count"], 3 + 4)

    def test_area_without_activity_counts_zero(self):
        self.assertEqual(self.post("calendar", lon=0).json["calendar"][0]["count"], 0)

    def test_monthly_cells_map_uses_same_circle_as_calendar(self):
        response = self.post("monthly-cells")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["total_cells"], 2)
        self.assertEqual(sum(row["cell_days"] for row in response.json["cells"]), 7)
        self.assertFalse(response.json["truncated"])
        self.assertEqual(self.post("monthly-cells", lon=0).json["cells"], [])

    def test_monthly_cells_requires_one_month(self):
        response = self.post("monthly-cells", date_time_to="2020-02-01")
        self.assertEqual(response.status_code, 400)

    def test_daily_breakdown_is_unavailable_in_monthly_release(self):
        result = self.post("cal_02")
        self.assertEqual(result.status_code, 503)

    def test_features_without_real_data_answer_503(self):
        for name in ("his_01", "hotspots"):
            with self.subTest(feature=name):
                self.assertEqual(self.post(name).status_code, 503)
        self.assertEqual(self.client.get("/api/hotspots.csv", query_string=self.body).status_code, 503)

    def test_month_without_coverage_is_503_not_zero(self):
        result = self.post("calendar", date_time_to="2020-02-01")
        self.assertEqual(result.status_code, 503)
        self.assertIn("2020-02", result.json["error"])

    def test_data_range_spans_the_covered_months(self):
        self.assertEqual(self.db.data_range(), (datetime(2020, 1, 1), datetime(2020, 1, 31, 23, 59, 59)))

    def test_capabilities_describe_the_published_data(self):
        response = self.client.get('/api/capabilities')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['series'], 'modis')
        self.assertEqual(response.json['unit'], 'cell_days')
        self.assertEqual(response.json['coverage'], {'from': '2020-01-01', 'to': '2020-01-31'})
        self.assertFalse(response.json['individual_hotspots'])
        self.assertTrue(response.json['monthly_cells'])
        self.assertIn('calendar', response.json['features'])
        self.assertNotIn('cal_02', response.json['features'])
        self.assertNotIn('hotspots', response.json['features'])


class PublicationTest(unittest.TestCase):
    def test_refuses_an_unfinished_import(self):
        with self.assertRaisesRegex(DataUnavailable, "import has not completed"):
            DuckDBStandIn(published_tables(completed=False))

    def test_requires_a_database_url(self):
        with mock.patch.object(config, "DATABASE_URL", None):
            with self.assertRaisesRegex(ValueError, "DATABASE_URL"):
                PostgresDatabase()


if __name__ == "__main__":
    unittest.main()
