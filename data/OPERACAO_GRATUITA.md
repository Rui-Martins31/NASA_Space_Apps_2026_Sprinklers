# Running without paid subscriptions

Processing still happens in the Colab notebooks. The backend reads a local copy of the final Parquet tables with DuckDB. Do not enable pay-as-you-go services or attach a payment method for this project.

## Capacity and pilot

On 11/26/2026 the shared folder held about 8.70 decimal GB of ZIPs in `raw` and 8.76 GB in `processed`, before the metrics. These are not the owner account's quota nor an estimate for the full project. `metrics` contains old tables and `.tmp` folders; do not treat that run as complete. Do not delete these files without checking their state.

On the account that pays for the files' quota, check the available space in Google Drive/Google One. A Drive mount on Colab does not reveal that quota. On Colab, after mounting the Drive and cloning the repository, measure the folders (the free disk value is the mount's, not the Drive quota):

```python
!python data/pipeline/scripts/storage_report.py /content/drive/MyDrive/Sprinklers
```

In notebook 02, set `RUN_DIAGNOSTIC = True` and run the diagnostic cell for 2018. The estimate covers the monthly table, not the whole pipeline. Write down the elapsed time, the peak memory shown by Colab, the temporary space in `/content` and the sizes of the three folders before and after a pilot. Use a separate output folder for a subset; do not publish the pilot as the full history. Repeat the measurements for the remaining batches and allow space for an extra copy during publishing. The duration and resources of free Colab are not guaranteed.

The ZIPs and the processed data already exceed the usual 15 GB of a free account. If they do not fit in the effective quota, keep verified copies on a team disk and plan the transfer per sensor/year. Do not delete the only copy. **The current notebooks need access to their input files while they run:** there is no automatic transfer in parts yet, nor a guarantee that every batch runs with only 15 GB; validate that before starting a full run.

Notebook 01 skips existing outputs; notebook 02 saves partials. When the base tables are replaced, notebook 02 invalidates the previous run records: run the dependent batches again. Do not run the notebooks and publish at the same time.

## Publishing the local copy

### Moving the validated MODIS results to another computer

The batch 1 MODIS 2000–2025 metrics are being made available in parts in the
[transfer folder on Drive](https://drive.google.com/drive/folders/139slkeSbz3gwf96w_gXTGVqHrbZ_3Ohl).
Download all the `modis_lote1.zip.blocoNNN` files and `manifest.json` into
the same folder, for example `C:\modis_parts`. From the repository root:

```powershell
python data/pipeline/scripts/restore_modis.py C:\modis_parts data\metrics
```

The command validates each part and refuses to replace an existing `data/metrics` folder.
About 12 GB of free space is needed during the restore (parts, temporary ZIP
and extracted data). This data is MODIS only, not the MODIS + VIIRS series.

Copy the `metrics` folder from the Drive to a local temporary folder, keeping its subdirectories. Only after the notebooks have finished:

```powershell
python -m pip install -r requirements.txt
python data/pipeline/scripts/publish_metrics.py C:\path\to\metrics data\metrics
```

The script requires `_runs` with `lote1`, refuses `.tmp`/`.old` folders, validates the row counts of the recorded tables and copies everything to a temporary folder before swapping the destination. You need capacity for the source, the destination and the temporary copy. If a system interruption leaves `metrics.backup` or `metrics.staging`, stop the backend, check which one is the complete copy and recover it by hand; the script does not delete these folders automatically. The row count does not prove that two files with the same number of rows have the same contents. Keep backups.

## Serving and sharing

The backend no longer reads the local Parquet: the real data is imported once into the hosted database (TiDB) with `data/pipeline/scripts/import_modis_postgres.py`, and the backend reads it from there (`DATABASE_URL`). See [backend/README.md](../backend/README.md#hosted-database).

The real backend currently serves the calendar and a few additive metrics, only for complete months with known coverage of the MODIS series (`config.DATA_SERIES`). Other requests, including anomalies and hotspots/CSV, return 503 with an explanation; the aggregated metric tables contain no individual observations. Historical and harmonization calculations for an area need their own implementation and validation. The frontend uses the calendar when the combined response is not available. Outside the coverage, pick supported dates; gaps are not filled with zeros.

To update, stop the backend and the tunnel, finish the pipeline, copy and publish a new version, and restart. For tests without real data, start with `BACKEND_DATA=mock`.
