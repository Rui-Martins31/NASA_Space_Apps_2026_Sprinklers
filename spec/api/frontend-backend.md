# API Frontend - Backend

---

## URL

URL: 127.0.0.1 \
Port: 8080 \
Endpoint: /api \
Features: /api/[name_of_feature]

---

## Features

`GET /api/capabilities` requires no request body. It returns `series` (`modis`
for the current real publication, `demo` for fixtures), `unit` (`cell_days` or
`demo_hotspots`), `coverage` (`from` and `to` dates), `features` (supported
endpoint names), and `individual_hotspots` (boolean). Clients should use this
response to label counts and show only supported actions.

Legend:
- feature:
    1. "all" - all KPIs, profiles, heatmap, etc
    2. "hotspots" - hotspots map
    3. "calendar" - calendar
    4. "anomalies" - graph that compares the values for a set of years (higher than the average is considered an anomaly)
    5. "[metric_id]" - one feature per metric of `spec/metricas_modis_viirs.csv`, e.g. "cal_05" (see "Features - Metrics")

---

## Request

### Common request body

Every request includes these fields:

```json
{
    "feature": str,
    "lat": float,
    "lon": float,
    "radius": float,
    "date_time_from": datetime,
    "date_time_to": datetime
}
```

- `feature`: {
    `"all"`,
    `"hotspots"`,
    `"calendar"`,
    `"anomalies"`
}
- `radius`: radius of the circle, in **km**.

---

## Features - Request and Response

### Feature - all

Method: POST \
Endpoint: 127.0.0.1:8080/api/all

Request:

```json
{
    "feature": "all",
    "lat": float,
    "lon": float,
    "radius": float,
    "date_time_from": datetime,
    "date_time_to": datetime
}
```

Response:

```json
{
    "feature": "all",
    "calendar": [],
    "anomalies": []
}
```

### Feature - hotspots

Method: POST \
Endpoint: 127.0.0.1:8080/api/hotspots

Request:

```json
{
    "feature": "hotspots",
    "lat": float,
    "lon": float,
    "radius": float,
    "date_time_from": datetime,
    "date_time_to": datetime,
    "max_points": int
}
```

Response:

```json
{
    "feature": "hotspots",
    "hotspots": [
        {
            "lat": float,
            "lon": float,
            "date_time": datetime,
            "confidence_class": "low" | "nominal" | "high"
        },
        {
            ...
        }
    ]
}
```

- `confidence_class`: {
    `low`,
    `nominal`,
    `high`
}

### Feature - calendar

Method: POST \
Endpoint: 127.0.0.1:8080/api/calendar

Request:

```json
{
    "feature": "calendar",
    "lat": float,
    "lon": float,
    "radius": float,
    "date_time_from": datetime,
    "date_time_to": datetime
}
```

Response:

```json
{
    "feature": "calendar",
    "calendar": [
        {
            "year": int,
            "month": int,
            "count": int
        },
        {
            ...
        }
    ]
}
```

### Feature - anomalies

Method: POST \
Endpoint: 127.0.0.1:8080/api/anomalies

Request:

```json
{
    "feature": "anomalies",
    "lat": float,
    "lon": float,
    "radius": float,
    "date_time_from": datetime,
    "date_time_to": datetime
}
```

Response:

```json
{
    "feature": "anomalies",
    "anomalies": [
        {
            "year": int,
            "month": int,
            "count": int,
            "mean": float,
            "anomaly": str
        },
        {
            ...
        }
    ]
}
```

- `mean`: the area's reference mean for that calendar month, as computed by the pipeline over its reference years (not over the requested period).
- `anomaly`: `"above"` when `count > mean`, otherwise `"normal"`.

### Feature -  export hotspots CSV

Method: GET \
Endpoint: 127.0.0.1:8080/api/hotspots.csv

Request:
```
/api/hotspots.csv?lat=39.5&lon=-8.0&radius=50&date_time_from=2020-01-01T00:00:00&date_time_to=2021-12-31T23:59:59
```

Response:
`text/csv` with `Content-Disposition: attachment`, columns `lat,lon,date_time,confidence_class`. Invalid parameters return `400` with `{"error": "<message>"}`.

### Errors

Every error is JSON, `{"error": "<message>"}`:

| Status | When | Example message |
|--------|------|-----------------|
| `400` | invalid request body or query string | `"radius must be greater than 0"` |
| `404` | unknown endpoint (e.g. `/api/alle`), or a metric not available yet | `"unknown endpoint /api/alle"`, `"metric qa_01 is not available yet"` |
| `405` | the endpoint exists but not for this method (the `Allow` header lists the valid ones) | `"GET is not allowed on /api/calendar; use POST"` |


---

## Features - Metrics

One feature per metric of `spec/metricas_modis_viirs.csv`.
The pipeline computes the values per grid chunk and stores them in the database; the backend keeps the
chunks inside the circle and combines them; the frontend only displays them.

- Feature name = metric `id` in lowercase with `_` (e.g. `CAL-05` → `"cal_05"`). The same name is the endpoint (`/api/cal_05`) and the request's `feature`.
- Metrics `APP-*` (app tests) and `EXT-*` (out of MVP) are not features.
- Names, descriptions and units shown in the app come from the CSV, not from the backend.

### Feature - [metric_id]

Method: POST \
Endpoint: 127.0.0.1:8080/api/[metric_id]

Request:

```json
{
    "feature": "cal_05",
    "lat": float,
    "lon": float,
    "radius": float,
    "date_time_from": datetime,
    "date_time_to": datetime
}
```

Response:

```json
{
    "feature": "cal_05",
    "value": ...,
    "unit": str,
    "note": str
}
```

- `value`: shape depends on the metric (table below).
- `value` = `null` when the metric cannot be computed for this request (e.g. no complete year, no data in the circle); `note` says why. Inside a list, a `null` item means the same for that month.
- `unit` (optional): overrides the unit from the CSV.
- `note` (optional): short remark shown under the value (e.g. `"complete years: 25 (2001–2025)"`, `"average over 37 grid chunk(s)"`).
- A metric that is not implemented yet returns `404` with `{"error": "metric qa_01 is not available yet"}`; the app shows it as "not available yet". Today: `qa_01`, `qa_06`, `qa_07`, `har_12`, `esp_05`.
- Invalid parameters return `400` with `{"error": "<message>"}`, like the other features.

How a circle's value is made from the chunks (0.01° grid):

- Counts (cell-days, detections) are **summed** over the chunks inside the circle; so are count-like statistics (`his_01`, `his_02`, `his_10`, `har_08`, `har_10`).
- Ratios, percentages, correlations and factors are **averaged** over the chunks (`note`: `"average over N grid chunk(s)"`). This approximates the circle's value: the database stores them per chunk, never per circle.
- `cal_*`, `his_03`, `his_04`, `his_07`, `his_08`, `his_09` and `esp_*` use the same rows as `calendar` and `anomalies`, so they always agree with them.
- `har_*` are computed over the whole record (`har_01`…`har_11`: MODIS and VIIRS common period, 2018 onwards), not the selected dates; `note` says so.

Value shapes by time scale:

| shape | JSON |
|-------|------|
| per month | `[{"year": int, "month": int, "value": float \| null}]`, one item per month of the period |
| per day | `[{"date": "YYYY-MM-DD", "value": float}]`, one item per day of the period |
| per year | `[{"year": int, "value": float}]`, one item per year of the period |
| per calendar month | `[float × 12]`, January → December |
| by category | `[{"key": str, "value": float}]`, sorted by key |

### Metrics and value shapes

| feature | metric | unit (CSV) | value | priority |
|---------|--------|------------|-------|----------|
| `cal_01` | Cell-days with detections | cell-days | `float` | MVP |
| `cal_02` | Daily activity | cell-days per day | per day | MVP |
| `cal_03` | Monthly activity | cell-days per month | per month | MVP |
| `cal_04` | Annual activity | cell-days per year | per year | MVP |
| `cal_05` | Total activity in the period | cell-days | `float` | MVP |
| `cal_06` | Peak month-year | month-year and cell-days | `{"year": int, "month": int, "count": float}` | MVP |
| `cal_07` | Peak year | year and cell-days | `{"year": int, "count": float}` (complete years only) | MVP |
| `cal_08` | Annual average activity | cell-days per year | `float` (complete years only) | MVP |
| `cal_09` | Historical average for the same month | cell-days per month | per month | MVP |
| `cal_10` | Days with detections | days | `float` | Optional |
| `cal_11` | Highest daily activity | date and cell-days | `{"date": "YYYY-MM-DD", "count": float}` | Optional |
| `cal_12` | Monthly seasonal profile | cell-days per month | per calendar month | MVP |
| `his_01` | Historical monthly median | cell-days per month | per calendar month | Desirable |
| `his_02` | Historical monthly range | cell-days per month | `[{"low": float, "high": float} × 12]` (Jan → Dec) | Desirable |
| `his_03` | Absolute monthly anomaly | cell-days | per month | MVP |
| `his_04` | Percentage monthly anomaly | % | per month | Desirable |
| `his_05` | Monthly standardized deviation (z-score) | standard deviations | per month | Desirable |
| `his_06` | Historical percentile of activity | percentile (0 to 100) | per month | Desirable |
| `his_07` | Comparable year-to-date cumulative | cell-days | per month | Desirable |
| `his_08` | Monthly year-over-year change | % | per month | Optional |
| `his_09` | Months above the historical range | months | per year | Desirable |
| `his_10` | Trend of annual totals | cell-days per year of trend | `float` | Optional |
| `esp_01` | Activity density | cell-days per 1,000 km² | `float` | Optional |
| `esp_02` | Distinct cells with detections | cells | `float` | Desirable |
| `esp_03` | Recurrence per cell | days per cell | `float` | Desirable |
| `esp_04` | Share of the grid with detections | % of cells | `float` | Optional |
| `esp_05` | Detection frequency per cell | % of observed days | not available yet (404) | Optional |
| `esp_06` | Inter-annual recurrence per cell | years per cell | `float` | Optional |
| `obs_01` | Raw detections by sensor and satellite | detections | by category | MVP |
| `obs_02` | Distribution by confidence class | detections and % | by category | MVP |
| `obs_03` | Detections after the quality filter | detections | `float` | MVP |
| `obs_04` | Percentage of nighttime detections | % of detections | by category (instrument) | Extra |
| `obs_05` | Median FRP | MW | `float` | Extra |
| `obs_06` | 90th percentile of FRP | MW | `float` | Extra |
| `obs_07` | Peak FRP | MW, timestamp and location | `{"date": "YYYY-MM-DD", "count": float}`; `note` = location | Extra |
| `obs_08` | FRP availability | % of detections | `float` | Extra |
| `obs_09` | Distribution by thermal source type | detections and % | by category | Optional |
| `obs_10` | Median detection pixel area | km² per pixel | `float` | Optional |
| `qa_01` | Schema validation rate | % of rows | not available yet (404) | MVP |
| `qa_02` | Filter retention rate | % of rows | `float` | MVP |
| `qa_03` | Records grouped per cell-day on the same satellite | grouped detections | `float` | MVP |
| `qa_04` | Redundancy between satellites of the same sensor | repeated cell-day observations | `float` | MVP |
| `qa_05` | Days with confirmed coverage | days and % | `float`; `note` = % | MVP |
| `qa_06` | Share of provisional activity | % of cell-days | not available yet (404) | Optional |
| `qa_07` | Latency of the latest available observation | hours or days | not available yet (404) | Extra |
| `har_01` | Matching cell-days between MODIS and VIIRS | cell-days | `float` | Validation |
| `har_02` | Jaccard overlap index | index from 0 to 1 | `float` | Validation |
| `har_03` | Comparable months used in the validation | months | `float` | Validation |
| `har_04` | Monthly Pearson correlation | coefficient from -1 to 1 | `float` | Validation |
| `har_05` | Monthly Spearman correlation | coefficient from -1 to 1 | `float` | Optional |
| `har_06` | MODIS to VIIRS adjustment factor | multiplier | `{"value": float, "low": float, "high": float}` | Validation |
| `har_07` | Uncertainty interval of the adjustment factor | lower and upper bounds of the multiplier | `{"value": float, "low": float, "high": float}` | Validation |
| `har_08` | Monthly mean absolute error (MAE) | cell-days per month | `float` | Validation |
| `har_09` | Weighted absolute percentage error (WAPE) | % | `float` | Validation |
| `har_10` | Mean monthly bias | cell-days per month | `float` | Validation |
| `har_11` | Error reduction after the adjustment | % | `float` | Validation |
| `har_12` | Residual step at the transition between sensors | cell-days per month | not available yet (404) | Validation |
| `har_13` | Sensitivity to grid size | cell-days or % | `float` (%) | Optional |
| `har_14` | Sensitivity to the confidence filter | cell-days or % | `float` (%) | Optional |

Examples:

```json
{ "feature": "cal_05", "value": 3158 }
{ "feature": "cal_03", "value": [{ "year": 2017, "month": 6, "value": 980 }, { "year": 2017, "month": 7, "value": 412 }] }
{ "feature": "cal_06", "value": { "year": 2017, "month": 6, "count": 980 } }
{ "feature": "cal_08", "value": 1203.4, "note": "complete years: 25 (2001–2025)" }
{ "feature": "cal_12", "value": [0, 1, 1, 1, 1, 40, 16, 42, 7, 11, 1, 1] }
{ "feature": "obs_02", "value": [{ "key": "MODIS · nominal", "value": 640 }, { "key": "VIIRS · high", "value": 412 }] }
{ "feature": "obs_05", "value": 46.35, "note": "average over 37 grid chunk(s)" }
{ "feature": "har_06", "value": { "value": 1.82, "low": 1.61, "high": 2.05 }, "note": "MODIS vs VIIRS over their common period (2018 onwards), not the selected dates" }
{ "feature": "cal_07", "value": null, "note": "no complete year in the period" }
```
