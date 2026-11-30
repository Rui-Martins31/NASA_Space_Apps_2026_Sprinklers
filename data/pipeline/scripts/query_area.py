"""Example of an area query (lat, lon, radius) on the per-cell tables, with DuckDB.

It shows, and the tests check, that the schema saved by the pipeline (columns `ilat, ilon, lat, lon,
lat_band` and folders partitioned by `series`/`lat_band`) is enough for the backend to fetch an area.
It is not the backend: only the reference query.

    python data/pipeline/scripts/query_area.py data/metrics l1_cal_monthly 38.72 -9.14 20 combined
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

EARTH_RADIUS_KM = 6371.0088
KM_PER_DEG_LAT = 111.195


def bounding_box(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    """(lat_min, lat_max, lon_min, lon_max) of the rectangle that contains the circle. It does not handle
    the antimeridian (±180) or the poles: in those cases it returns the whole world in longitude."""
    dlat = radius_km / KM_PER_DEG_LAT
    lat_min, lat_max = max(-90.0, lat - dlat), min(90.0, lat + dlat)
    cos_lat = math.cos(math.radians(max(abs(lat_min), abs(lat_max))))
    if cos_lat < 1e-6:
        return lat_min, lat_max, -180.0, 180.0
    dlon = radius_km / (KM_PER_DEG_LAT * cos_lat)
    if dlon >= 180 or lon - dlon < -180 or lon + dlon > 180:
        return lat_min, lat_max, -180.0, 180.0
    return lat_min, lat_max, lon - dlon, lon + dlon


def area_monthly_series(root, table: str, lat: float, lon: float, radius_km: float, series: str,
                        value: str = "cell_days"):
    """Sum of `value` per (year, month) over the cells whose CENTER is within `radius_km` of (lat, lon).
    Returns a DataFrame [year, month, value, n_cells]. Uses pruning by `lat_band` and by
    `lat`/`lon` before the distance (haversine)."""
    import duckdb
    lat_min, lat_max, lon_min, lon_max = bounding_box(lat, lon, radius_km)
    path = (Path(root) / table).as_posix().replace("'", "''")
    con = duckdb.connect()
    try:
        return con.execute(f"""
            SELECT year, month, SUM({value})::BIGINT AS {value}, COUNT(DISTINCT cell)::BIGINT AS n_cells
            FROM read_parquet('{path}/**/*.parquet', hive_partitioning=true)
            WHERE series = ?
              AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?
              AND 2 * {EARTH_RADIUS_KM} * asin(sqrt(
                    pow(sin(radians(lat - ?) / 2), 2)
                    + cos(radians(?)) * cos(radians(lat)) * pow(sin(radians(lon - ?) / 2), 2))) <= ?
            GROUP BY year, month ORDER BY year, month
        """, [series, lat_min, lat_max, lon_min, lon_max, lat, lat, lon, radius_km]).df()
    finally:
        con.close()


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 6:
        print(__doc__)
        return 2
    root, table, lat, lon, radius, series = args
    print(area_monthly_series(root, table, float(lat), float(lon), float(radius), series).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
