import sys
import tempfile
import unittest
from pathlib import Path
from datetime import datetime

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import create_app
from src.database.pipeline_database import PipelineDatabase


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        with duckdb.connect() as con:
            def table(name, query):
                folder = root / name
                folder.mkdir()
                path = (folder / 'part.parquet').as_posix()
                con.execute(f"COPY ({query}) TO '{path}' (FORMAT PARQUET)")
            table('_runs', "SELECT 'lote1' AS lote")
            table('l1_meta_month_validity', "SELECT 'combined' AS series, 2020 AS year, 1 AS month, false AS partial, 0 AS n_unknown_days")
            table('l1_cal_monthly', "SELECT 0.0 AS lat, 179.9 AS lon, 2020 AS year, 1 AS month, 'combined' AS series, 3 AS cell_days UNION ALL SELECT 0.0, -179.9, 2020, 1, 'combined', 4")
            table('l1_cal_daily', "SELECT 0.0 AS lat, 179.9 AS lon, DATE '2020-01-01' AS date, true AS in_modis, false AS in_viirs")
        self.db = PipelineDatabase(root)
        self.client = create_app(self.db).test_client()
        self.body = {'lat': 0, 'lon': 180, 'radius': 50, 'date_time_from': '2020-01-01', 'date_time_to': '2020-01-31'}

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, name, **changes):
        return self.client.post('/api/' + name, json={**self.body, **changes, 'feature': name})

    def test_antimeridian_and_zero_activity(self):
        self.assertEqual(self.post('calendar').json['calendar'][0]['count'], 7)
        self.assertEqual(self.post('calendar', lon=0).json['calendar'][0]['count'], 0)

    def test_daily_and_unsupported(self):
        result = self.post('cal_02')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['value'][0]['value'], 1)
        self.assertEqual(self.post('his_01').status_code, 503)
        self.assertEqual(self.post('hotspots').status_code, 503)
        self.assertEqual(self.client.get('/api/hotspots.csv', query_string=self.body).status_code, 503)

    def test_missing_coverage_is_not_zero(self):
        self.assertEqual(self.post('calendar', date_time_to='2020-02-01').status_code, 503)


if __name__ == '__main__':
    unittest.main()
