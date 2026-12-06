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
CREATE TABLE IF NOT EXISTS modis_import_chunks (
  year INTEGER NOT NULL, table_name TEXT NOT NULL, chunk_index INTEGER NOT NULL,
  row_count INTEGER NOT NULL,
  PRIMARY KEY (year, table_name, chunk_index)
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


def csv_batches(csv_path, batch_rows=25_000):
    """The exported columns are numeric or ISO dates, so each CSV line is one row."""
    with csv_path.open('rb') as file:
        header = file.readline()
        if not header:
            raise ValueError(f'empty CSV export: {csv_path}')
        index = 0
        while True:
            lines = []
            for _ in range(batch_rows):
                line = file.readline()
                if not line:
                    break
                lines.append(line)
            if not lines:
                break
            yield index, len(lines), b''.join(lines)
            index += 1


def import_csv(connection, table, columns, csv_path, year, expected):
    prior = connection.execute(
        'SELECT row_count FROM modis_import_progress WHERE year = %s AND table_name = %s',
        (year, table),
    ).fetchone()
    if prior:
        if prior[0] != expected:
            raise ValueError(f'{table} {year}: source row count changed since the previous import')
        return False
    completed = dict(connection.execute(
        'SELECT chunk_index, row_count FROM modis_import_chunks WHERE year = %s AND table_name = %s',
        (year, table),
    ).fetchall())
    total = 0
    seen = set()
    for index, row_count, data in csv_batches(csv_path):
        total += row_count
        seen.add(index)
        if index in completed:
            if completed[index] != row_count:
                raise ValueError(f'{table} {year}: source changed at chunk {index}')
            continue
        with connection.transaction():
            with connection.cursor() as cursor:
                with cursor.copy(f'COPY {table} ({columns}) FROM STDIN WITH (FORMAT csv)') as copy:
                    copy.write(data)
                cursor.execute(
                    'INSERT INTO modis_import_chunks (year, table_name, chunk_index, row_count) VALUES (%s, %s, %s, %s)',
                    (year, table, index, row_count),
                )
        if index % 20 == 0:
            print(f'{table} {year}: {total:,}/{expected:,} rows processed', flush=True)
    if total != expected or set(completed) - seen:
        raise ValueError(f'{table} {year}: source export changed; expected {expected}, found {total}')
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute('INSERT INTO modis_import_progress (year, table_name, row_count) VALUES (%s, %s, %s)',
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
            print(f'Pilot year {args.pilot_year} imported; publication remains inactive. Run again without --pilot-year to finish.', flush=True)
            return
        with pg.transaction():
            with pg.cursor() as cursor:
                cursor.executemany("INSERT INTO modis_month_validity (year, month, partial, n_unknown_days) VALUES (%s, %s, %s, %s) ON CONFLICT (year, month) DO UPDATE SET partial = EXCLUDED.partial, n_unknown_days = EXCLUDED.n_unknown_days", months)
                cursor.execute('SELECT count(*) FROM modis_month_validity')
                if cursor.fetchone()[0] != len(months):
                    raise ValueError('MODIS coverage import is incomplete')
        for table in ('modis_monthly', 'modis_daily'):
            expected = pg.execute(
                'SELECT sum(row_count) FROM modis_import_progress WHERE table_name = %s',
                (table,),
            ).fetchone()[0]
            committed = pg.execute(
                'SELECT sum(row_count) FROM modis_import_chunks WHERE table_name = %s',
                (table,),
            ).fetchone()[0]
            if committed != expected:
                raise ValueError(f'{table}: committed {committed} rows, expected {expected}')
            print(f'{table}: verified {committed:,} committed rows', flush=True)
        # A global index over the full archive can exceed an hour on Starter.
        # TiDB documents 0 as disabling the session statement timeout.
        pg.execute('SET statement_timeout = 0')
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
