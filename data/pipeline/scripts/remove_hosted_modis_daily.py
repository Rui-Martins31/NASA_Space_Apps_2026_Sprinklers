"""Remove the oversized hosted daily copy after verifying its local Parquet source.

The monthly SQL release remains intact. Run without --apply to inspect the
counts first; --apply drops only modis_daily from the hosted database.
"""

import argparse
import os
from pathlib import Path

import duckdb
import psycopg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path,
                        default=Path(__file__).resolve().parents[3] / 'data' / 'metrics')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    daily = args.source.resolve() / 'l1_cal_daily'
    if not daily.is_dir() or not next(daily.rglob('*.parquet'), None):
        raise FileNotFoundError(f'validated daily Parquet is missing: {daily}')
    path = (daily / '**' / '*.parquet').as_posix()
    with duckdb.connect() as duck:
        source_rows = duck.execute(
            'SELECT count(*) FROM read_parquet(?, hive_partitioning=true) WHERE in_modis',
            [path],
        ).fetchone()[0]
    url = os.environ.get('DATABASE_URL')
    if not url:
        raise SystemExit('Set DATABASE_URL to the hosted PostgreSQL connection string')
    with psycopg.connect(url, autocommit=True) as pg:
        published = pg.execute('SELECT completed FROM modis_publication WHERE id = 1').fetchone()
        if published and published[0]:
            raise ValueError('Refusing to alter an already published dataset')
        imported = pg.execute(
            "SELECT sum(row_count) FROM modis_import_progress WHERE table_name = 'modis_daily'"
        ).fetchone()[0]
        if not source_rows or source_rows != imported:
            raise ValueError(f'Daily source/import mismatch: local {source_rows}, hosted {imported}')
        active = pg.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE query LIKE 'CREATE INDEX%modis_daily%'"
        ).fetchone()[0]
        if active:
            raise ValueError('Daily index build is still active')
        print(f'Validated local daily source: {source_rows:,} rows', flush=True)
        if args.apply:
            pg.execute('SET statement_timeout = 0')
            pg.execute('DROP TABLE IF EXISTS modis_daily')
            print('Dropped hosted modis_daily; local Parquet remains intact', flush=True)
        else:
            print('Dry run only. Pass --apply to remove the hosted daily table.', flush=True)


if __name__ == '__main__':
    main()
