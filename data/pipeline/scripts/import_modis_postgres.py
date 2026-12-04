"""Import validated batch 1 MODIS metrics into PostgreSQL-compatible storage.

Usage: DATABASE_URL=... python data/pipeline/scripts/import_modis_postgres.py [data/metrics]
The source Parquet remains local. Imports resume at the last completed year.
Needs duckdb and psycopg[binary].

The backend reads these tables (backend/src/config.py POSTGRES_TABLES): a
change to their names or columns here must be made there too.
"""

import os
import argparse
import tempfile
from pathlib import Path

import duckdb
import psycopg


SCHEMA = """
CREATE TABLE IF NOT EXISTS modis_monthly (
  lat DOUBLE PRECISION NOT NULL, lon DOUBLE PRECISION NOT NULL,
  year INTEGER NOT NULL, month INTEGER NOT NULL, month_key INTEGER NOT NULL,
  cell_days INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS modis_daily (
  lat DOUBLE PRECISION NOT NULL, lon DOUBLE PRECISION NOT NULL,
  date DATE NOT NULL
);
CREATE TABLE IF NOT EXISTS modis_month_validity (
  year INTEGER NOT NULL, month INTEGER NOT NULL,
  partial BOOLEAN NOT NULL, n_unknown_days INTEGER NOT NULL,
  PRIMARY KEY (year, month)
);
CREATE TABLE IF NOT EXISTS modis_import_progress (
  year INTEGER NOT NULL, table_name TEXT NOT NULL, row_count BIGINT NOT NULL,
  PRIMARY KEY (year, table_name)
);
CREATE TABLE IF NOT EXISTS modis_publication (
  id INTEGER PRIMARY KEY, completed BOOLEAN NOT NULL,
  start_month INTEGER NOT NULL, end_month INTEGER NOT NULL
);
"""


def check_source(source):
    """Refuse to import an incomplete publication: every table present, and batch 1 (`lote1`) recorded as completed."""
    for table in ('l1_cal_monthly', 'l1_cal_daily', 'l1_meta_month_validity', '_runs'):
        folder = source / table
        if not folder.is_dir() or not next(folder.rglob('*.parquet'), None):
            raise FileNotFoundError(f'missing Parquet table: {folder}')
    runs_path = (source / '_runs' / '**' / '*.parquet').as_posix()
    with duckdb.connect() as con:
        if not con.execute("SELECT 1 FROM read_parquet(?) WHERE lote = 'lote1'", [runs_path]).fetchall():
            raise ValueError('lote1 has not completed; refusing incomplete data')


def export_year(con, source, table, year, destination):
    source_path = (source / table / '**' / '*.parquet').as_posix().replace("'", "''")
    output_path = destination.as_posix().replace("'", "''")
    if table == 'l1_cal_monthly':
        query = ("SELECT lat, lon, year, month, year * 100 + month AS month_key, cell_days "
                 f"FROM read_parquet('{source_path}', hive_partitioning=true) "
                 f"WHERE series = 'modis' AND year = {year}")
    else:
        query = ("SELECT lat, lon, CAST(date AS DATE) AS date "
                 f"FROM read_parquet('{source_path}', hive_partitioning=true) "
                 f"WHERE in_modis AND date >= DATE '{year}-01-01' "
                 f"AND date < DATE '{year + 1}-01-01'")
    expected = con.execute(f"SELECT count(*) FROM ({query})").fetchone()[0]
    con.execute(f"COPY ({query}) TO '{output_path}' (FORMAT CSV, HEADER true)")
    return expected


def import_csv(connection, table, columns, csv_path, year, expected):
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT row_count FROM modis_import_progress WHERE year = %s AND table_name = %s", (year, table))
            prior = cursor.fetchone()
            if prior:
                if prior[0] != expected:
                    raise ValueError(f"{table} {year}: source row count changed since the previous import")
                return False
            with cursor.copy(f"COPY {table} ({columns}) FROM STDIN WITH (FORMAT csv, HEADER true)") as copy:
                with csv_path.open('rb') as file:
                    while chunk := file.read(8 * 1024 * 1024):
                        copy.write(chunk)
            cursor.execute(f"SELECT count(*) FROM {table} WHERE {'year' if table == 'modis_monthly' else 'EXTRACT(YEAR FROM date)'} = %s", (year,))
            actual = cursor.fetchone()[0]
            if actual != expected:
                raise ValueError(f"{table} {year}: imported {actual} rows, expected {expected}")
            cursor.execute("INSERT INTO modis_import_progress (year, table_name, row_count) VALUES (%s, %s, %s)",
                           (year, table, expected))
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', nargs='?', type=Path,
                        default=Path(__file__).resolve().parents[3] / 'data' / 'metrics')
    parser.add_argument('--pilot-year', type=int,
                        help='Import and verify only this year; leave the publication inactive for a free-quota pilot')
    args = parser.parse_args()
    source = args.source.resolve()
    check_source(source)
    url = os.environ.get('DATABASE_URL')
    if not url:
        raise SystemExit('Set DATABASE_URL to a hosted PostgreSQL connection string')
    duck = duckdb.connect()
    validity_path = (source / 'l1_meta_month_validity' / '**' / '*.parquet').as_posix()
    months = duck.execute("SELECT year, month, partial, n_unknown_days FROM read_parquet(?, hive_partitioning=true) WHERE series = 'modis' ORDER BY year, month", [validity_path]).fetchall()
    if not months:
        raise ValueError('No MODIS month validity rows in the source')
    years = sorted({row[0] for row in months})
    if args.pilot_year is not None:
        if args.pilot_year not in years:
            parser.error(f'{args.pilot_year} is not present in the validated MODIS source')
        years = [args.pilot_year]
    with psycopg.connect(url, autocommit=True) as pg:
        for statement in SCHEMA.strip().split(';'):
            if statement.strip():
                pg.execute(statement)
        existing = pg.execute('SELECT completed FROM modis_publication WHERE id = 1').fetchone()
        if existing and existing[0]:
            raise ValueError('A completed MODIS publication already exists; refusing to overwrite it')
        for year in years:
            for parquet_table, sql_table, columns in (
                ('l1_cal_monthly', 'modis_monthly', 'lat, lon, year, month, month_key, cell_days'),
                ('l1_cal_daily', 'modis_daily', 'lat, lon, date'),
            ):
                prior = pg.execute('SELECT row_count FROM modis_import_progress WHERE year = %s AND table_name = %s',
                                   (year, sql_table)).fetchone()
                if prior:
                    print(f'{sql_table} {year}: already imported {prior[0]:,} rows', flush=True)
                    continue
                with tempfile.TemporaryDirectory(prefix='modis_pg_') as temp:
                    csv_path = Path(temp) / f'{sql_table}_{year}.csv'
                    expected = export_year(duck, source, parquet_table, year, csv_path)
                    if import_csv(pg, sql_table, columns, csv_path, year, expected):
                        print(f'{sql_table} {year}: {expected:,} rows', flush=True)
        if args.pilot_year is not None:
            print(f'Pilot year {args.pilot_year} verified; publication remains inactive. Run again without --pilot-year to finish.', flush=True)
            return
        with pg.transaction():
            with pg.cursor() as cursor:
                cursor.executemany("INSERT INTO modis_month_validity (year, month, partial, n_unknown_days) VALUES (%s, %s, %s, %s) ON CONFLICT (year, month) DO UPDATE SET partial = EXCLUDED.partial, n_unknown_days = EXCLUDED.n_unknown_days", months)
                cursor.execute('SELECT count(*) FROM modis_month_validity')
                if cursor.fetchone()[0] != len(months):
                    raise ValueError('MODIS coverage import is incomplete')
        pg.execute('CREATE INDEX IF NOT EXISTS modis_monthly_box_idx ON modis_monthly (lat, lon, month_key)')
        pg.execute('CREATE INDEX IF NOT EXISTS modis_daily_box_idx ON modis_daily (lat, lon, date)')
        with pg.transaction():
            with pg.cursor() as cursor:
                first = months[0][0] * 100 + months[0][1]
                last = months[-1][0] * 100 + months[-1][1]
                cursor.execute('INSERT INTO modis_publication (id, completed, start_month, end_month) VALUES (1, true, %s, %s)', (first, last))
    print('MODIS PostgreSQL publication complete')


if __name__ == '__main__':
    main()
