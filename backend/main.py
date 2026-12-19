"""Backend API — see spec/api/frontend-backend.md.

The backend is a middleman: it asks the database for the chunks around the
requested circle, keeps the ones inside it and passes the result on. The
metrics themselves are computed by the pipeline.

Run:   python main.py                   (hosted database when DATABASE_URL is set; otherwise mock)
       python main.py --data mock       (mock data even when DATABASE_URL is set)
       BACKEND_DATA=mock python main.py
"""

import argparse
import csv
import io

from flask import Flask, Response, jsonify, request, send_from_directory
from pathlib import Path

from src import config, features
from src.database import DataUnavailable, open_database
from src.query_validation import parse_query, parse_query_string


def create_app(database):
    app = Flask(__name__)
    app.json.sort_keys = False  # keep the field order from the spec

    @app.get("/api/capabilities")
    def api_capabilities():
        """Describe the published series so clients never infer data from branding."""
        first, last = database.data_range()
        real = hasattr(database, "check_feature")
        return jsonify({
            "series": config.DATA_SERIES if real else "demo",
            "unit": "cell_days" if real else "demo_hotspots",
            "coverage": {"from": first.date().isoformat(), "to": last.date().isoformat()},
            "features": sorted(getattr(database, "real_features", config.REAL_DATA_FEATURES) if real else
                               set(config.FEATURES + config.METRICS) - set(config.METRICS_NOT_AVAILABLE)),
            "individual_hotspots": not real,
            "daily_cells": hasattr(database, "daily_cells"),
            "monthly_cells": real and hasattr(database, "monthly_cells"),
        })

    @app.errorhandler(DataUnavailable)
    def data_unavailable(error):
        return jsonify({"error": str(error)}), 503

    @app.after_request
    def allow_cors(response):
        # Let the frontend call the API from another port during development.
        response.headers["Access-Control-Allow-Origin"]  = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        
        return response

    @app.errorhandler(404)
    def unknown_endpoint(_error):
        # Any URL with no route gets a JSON error; a metric of the CSV that is
        # not served yet says so, for the app to show "not available yet".
        name = request.path.removeprefix("/api/")
        if name in config.METRICS_NOT_AVAILABLE:
            message = config.ERROR_NOT_AVAILABLE.format(metric=name)
        else:
            message = config.ERROR_UNKNOWN_ENDPOINT.format(path=request.path)
        return jsonify({"error": message}), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        # The URL exists but not for this method (e.g. GET /api/calendar).
        allowed = sorted(set(error.valid_methods or []) - {"HEAD", "OPTIONS"})
        message = config.ERROR_WRONG_METHOD.format(method=request.method, path=request.path,
                                                   allowed=", ".join(allowed))
        return jsonify({"error": message}), 405, {"Allow": ", ".join(allowed)}

    def handle(feature, build_response):
        try:
            query = parse_query(request.get_json(silent=True), feature)

        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        
        if hasattr(database, "check_feature"):
            database.check_feature(feature, query)
        return jsonify({"feature": feature, **build_response(query)})

    @app.post("/api/all")
    def api_all():
        def build(query):
            calendar  = features.calendar(database, query)
            anomalies = features.anomalies(database, query, calendar)
            return {
                "calendar": calendar,
                "anomalies": anomalies
            }
        
        return handle("all", build)

    @app.post("/api/hotspots")
    def api_hotspots():
        def build(query):
            hotspots = features.hotspots(database, query, limit=query["max_points"])
            return {
                "hotspots": [hotspot_to_json(h) for h in hotspots]
            }

        return handle("hotspots", build)

    @app.post("/api/calendar")
    def api_calendar():
        def build(query):
            calendar = features.calendar(database, query)
            return {
                "calendar": calendar
            }

        return handle("calendar", build)

    @app.post("/api/monthly-cells")
    def api_monthly_cells():
        try:
            query = parse_query(request.get_json(silent=True), "monthly-cells")
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        if not hasattr(database, "monthly_cells"):
            raise DataUnavailable(config.ERROR_NO_HOTSPOTS)
        start, end = query["date_time_from"], query["date_time_to"]
        if (start.year, start.month) != (end.year, end.month):
            return jsonify({"error": "monthly-cells requires a single month"}), 400
        database.check_feature("calendar", query)
        return jsonify({"feature": "monthly-cells", **features.monthly_cells(database, query)})

    @app.post("/api/anomalies")
    def api_anomalies():
        def build(query):
            anomalies = features.anomalies(database, query)
            return {
                "anomalies": anomalies
            }

        return handle("anomalies", build)

    # One endpoint per metric: "cal_05" in config.METRICS is POST /api/cal_05,
    # with "feature": "cal_05", answered by features.cal_05.
    for name in config.METRICS:
        compute = getattr(features, name)

        def api_metric(name=name, compute=compute):
            return handle(name, lambda query: compute(database, query))

        app.add_url_rule(f"/api/{name}", endpoint=name, view_func=api_metric, methods=["POST"])

    @app.get("/api/hotspots.csv")
    def api_hotspots_csv():
        """Every hotspot in the circle and period (no max_points), streamed as CSV."""
        try:
            query = parse_query_string(request.args, "hotspots_csv")

        except ValueError as error:
            return jsonify({"error": str(error)}), 400

        if hasattr(database, "check_feature"):
            database.check_feature("hotspots", query)
        hotspots = features.hotspots(database, query)
        return Response(
            hotspots_to_csv(hotspots),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment"}
        )

    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"

    @app.get("/")
    def frontend():
        if not dist.is_dir():
            return unknown_endpoint(None)
        return send_from_directory(dist, "index.html")

    @app.get("/assets/<path:path>")
    def frontend_assets(path):
        return send_from_directory(dist / "assets", path)

    @app.get("/favicon.svg")
    def favicon():
        return send_from_directory(dist, "favicon.svg")

    return app


def hotspot_to_json(hotspot):
    """Same hotspot, with the date as an ISO-8601 string."""
    return {
        "lat": hotspot["lat"],
        "lon": hotspot["lon"],
        "date_time": hotspot["date_time"].isoformat(),
        "confidence_class": hotspot["confidence_class"]
    }


def hotspots_to_csv(hotspots):
    """CSV text, yielded in pieces as it is written, so a large export never sits in memory."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(config.HOTSPOTS_CSV_COLUMNS)

    for hotspot in hotspots:
        row = hotspot_to_json(hotspot)
        writer.writerow([row[column] for column in config.HOTSPOTS_CSV_COLUMNS])

        if buffer.tell() > config.CSV_STREAM_PIECE_BYTES:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()

    yield buffer.getvalue()


def parse_arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data",
        choices=config.DATA_OPTIONS,
        default=config.DATA,
        help="mock = CSV files, postgres = the hosted database (default: $BACKEND_DATA, else postgres when $DATABASE_URL is set, else mock)"
    )
    parser.add_argument(
        "--mock-dir",
        default=config.MOCK_DATA_DIR,
        help="folder with the mock CSV files (only for --data mock)"
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_arguments()

    try:
        database = open_database(args.data, mock_dir=args.mock_dir)

    except (FileNotFoundError, NotImplementedError, ValueError) as error:
        raise SystemExit(f"Cannot start with --data {args.data}: {error}")

    print(f"Data: {args.data}")
    app = create_app(database)
    app.run(host=config.HOST, port=config.PORT)
