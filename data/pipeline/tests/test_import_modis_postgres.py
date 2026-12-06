"""Protect the row boundaries used by the hosted MODIS importer."""

from data.pipeline.scripts.import_modis_postgres import csv_batches


def test_csv_batches_drop_header_and_keep_every_row(tmp_path):
    source = tmp_path / 'year.csv'
    source.write_bytes(b'lat,lon,date\n1,2,2025-01-01\n3,4,2025-01-02\n5,6,2025-01-03\n')

    batches = list(csv_batches(source, batch_rows=2))

    assert [(index, count) for index, count, _ in batches] == [(0, 2), (1, 1)]
    assert b''.join(data for _, _, data in batches) == (
        b'1,2,2025-01-01\n3,4,2025-01-02\n5,6,2025-01-03\n'
    )
