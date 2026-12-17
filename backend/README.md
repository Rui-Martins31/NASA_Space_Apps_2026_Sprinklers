# Backend

API implementing [spec/api/frontend-backend.md](../spec/api/frontend-backend.md).

The backend is a middleman. The pipeline computes the metrics per grid chunk
(0.01° cells) and stores them in a database; the backend asks the database for
the lat/lon box around the requested circle, drops the chunks outside the
circle and combines the rest: counts are summed, ratios and statistics are
averaged over the chunks. It computes no statistics of its own.

```
frontend ──POST /api/<feature>──▶ main.py ──▶ features.py ──box query──▶ database/ (mock CSVs | pipeline database)
                                                  └── trim to circle, combine chunks
```

Features: `all`, `hotspots`, `calendar`, `anomalies`, the CSV export, and one
feature per metric of `spec/metricas_modis_viirs.csv` (`/api/cal_05`, ...),
listed in `config.METRICS`.

## Files

| File | What it does |
|---|---|
| `main.py` | Flask app, the endpoints, `--data` switch |
| `src/config.py` | Every setting and constant, the list of metric features, notes and error messages |
| `src/query_validation.py` | Checks the request body / query string |
| `src/features.py` | One function per API feature: query the box, trim to the circle, combine chunks |
| `src/circle_geometry.py` | Helpers: box around a circle (handles poles and the 180° meridian), point in box / circle, chunks in a circle |
| `src/database/__init__.py` | `open_database("mock" \| "postgres")` and the queries every database answers |
| `src/database/mock_database.py` | Mock files standing in for the database |
| `src/database/postgres_database.py` | The hosted database (TiDB): the real data, MODIS lote 1 for now |
| `test/mock_data/` | The mock CSV files ([README](test/mock_data/README.md)) |
| `test/` | Tests and the scripts that generate the mock data |
| `deploy/` | Production deployment to Google Cloud Run ([README](deploy/README.md)) |

## Run

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python main.py                                 # mock data
DATABASE_URL='<connection string>' .venv/bin/python main.py   # the hosted database (real data)
```

The real data lives only in the hosted database: the full dataset is too big
for a laptop. Day-to-day work and the tests use the mock data; with
`DATABASE_URL` set, `--data mock` still forces mock.

`--mock-dir <folder>` serves a different set of mock CSV files.

The API runs at `http://127.0.0.1:8080`. Examples:

```bash
curl -X POST http://127.0.0.1:8080/api/calendar -H 'Content-Type: application/json' -d '{
  "feature": "calendar", "lat": 39.5, "lon": -8.0, "radius": 50,
  "date_time_from": "2020-01-01T00:00:00", "date_time_to": "2021-12-31T23:59:59"}'

# one metric: same body, "feature" = the metric's name
curl -X POST http://127.0.0.1:8080/api/cal_05 -H 'Content-Type: application/json' -d '{
  "feature": "cal_05", "lat": 39.5, "lon": -8.0, "radius": 50,
  "date_time_from": "2020-01-01T00:00:00", "date_time_to": "2021-12-31T23:59:59"}'

# every hotspot in the circle, streamed as CSV (no max_points cap)
curl -o hotspots.csv 'http://127.0.0.1:8080/api/hotspots.csv?lat=39.5&lon=-8.0&radius=50&date_time_from=2020-01-01T00:00:00&date_time_to=2021-12-31T23:59:59'
```

Errors are JSON, `{"error": "<message>"}`: `400` for invalid parameters, `404` for an
unknown endpoint (e.g. `/api/alle`) or a metric not available yet (e.g. `/api/qa_01`),
`405` for the wrong method (e.g. `GET /api/calendar`).

## Adding a metric

1. Add its name (`"cal_05"`) to `config.METRICS` (and remove it from `METRICS_NOT_AVAILABLE`).
2. Write the function of that name in `src/features.py`; it returns `{"value": ...}` and maybe a `"note"`.
3. If it reads new per-chunk values, add them to the mock data (`test/build_mock_metrics.py`).

`main.py` creates `POST /api/<name>` for every name in `config.METRICS`.

## Hosted database

Create a **PostgreSQL-compatible** TiDB Cloud Starter instance. The MySQL-compatible
instance has a different protocol and will not work with this adapter. Copy its
TLS connection string into `DATABASE_URL` locally; keep it out of Git. Then run
`python data/pipeline/scripts/import_modis_postgres.py` from the repository root
(it is a data step, not part of the deployed backend). The importer
reads the validated lote 1 Parquet, copies one year at a time, verifies row
counts, and resumes after completed years. It publishes the dataset only when
all years, validity rows, and indexes are present. The import requires this PC
to remain on until it finishes; later website requests do not.

The root [Dockerfile](../Dockerfile) builds the frontend and backend in one
image. [render.yaml](../render.yaml) describes a free Render web service.
Connect the repository in Render and set `DATABASE_URL` there as a secret. The
frontend calls the backend at the same HTTPS origin; the backend queries TiDB.
Anywhere else, setting `DATABASE_URL` is enough; without it the backend serves
mock data.

This publication contains MODIS cell-day metrics from lote 1 only
(`config.DATA_SERIES`). The schema
can gain VIIRS and later lots after their source files and coverage have been
validated. Raw source files stay in the source archive, not in the serving SQL
database. Features requiring individual detections or unsupported aggregation
return 503 until the corresponding data and computation are connected.

### Daily migration

The importer needs only `l1_cal_daily`, `l1_meta_month_validity` and `_runs`.
The API groups daily cell-days by cell and month on demand. Coverage metadata
keeps unknown months separate from months with zero activity.

For a completed import from the previous dual-table importer, deploy the new
backend and verify calendar results against the daily table first. No reload is
needed. For an interrupted import, stop the old importer and verify that the
original daily Parquet is available before freeing space. After backing up the
legacy monthly table, run this once on the target database:

```sql
BEGIN;
DROP TABLE IF EXISTS modis_monthly;
DELETE FROM modis_import_progress WHERE table_name = 'modis_monthly';
COMMIT;
```

Resume interrupted imports with the command above using the same source.
If a custom monthly-only import was marked complete, verify the daily source
and take the API offline before clearing the completion row
(`DELETE FROM modis_publication WHERE id = 1;`) and running the importer.

## Tests

```bash
.venv/bin/pip install -r test/requirements.txt   # once: adds what only the tests need
.venv/bin/python -m unittest discover test
```
