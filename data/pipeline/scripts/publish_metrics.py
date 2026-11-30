"""Publish a verified snapshot of completed pipeline tables to a local folder.

Run while notebooks and the backend are stopped:
    python data/pipeline/scripts/publish_metrics.py SOURCE DESTINATION
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import duckdb


def validate(root):
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"source folder does not exist: {root}")
    if any(p.is_dir() and p.name.endswith((".tmp", ".old")) for p in root.iterdir()):
        raise ValueError("there are temporary tables: finish or recover the run before publishing")
    runs = root / "_runs"
    if not runs.is_dir() or not list(runs.rglob("*.parquet")):
        raise ValueError("_runs is missing: no completed run recorded")
    with duckdb.connect() as con:
        rows = con.execute("SELECT lote, tables FROM read_parquet(?)", [(runs / "**" / "*.parquet").as_posix()]).fetchall()
        if not any(lote == "lote1" for lote, _ in rows):
            raise ValueError("lote1 has not completed")
        counts = {}
        for _, tables in rows:
            counts.update(json.loads(tables))
        for name, expected in counts.items():
            if Path(name).name != name or name.startswith("_"):
                raise ValueError(f"invalid table name: {name}")
            table = root / name
            if not table.is_dir() or not list(table.rglob("*.parquet")):
                raise ValueError(f"missing table: {name}")
            count = con.execute("SELECT count(*) FROM read_parquet(?, hive_partitioning=true)", [(table / "**" / "*.parquet").as_posix()]).fetchone()[0]
            if count != expected:
                raise ValueError(f"incomplete table {name}: {count} != {expected}")
    return sorted(["_runs", *counts])


def publish(source, dest):
    source, dest = Path(source).resolve(), Path(dest).resolve()
    if source == dest or source in dest.parents or dest in source.parents:
        raise ValueError("source and destination must be independent folders")
    names = validate(source)
    stage = dest.with_name(dest.name + ".staging")
    backup = dest.with_name(dest.name + ".backup")
    if stage.exists() or backup.exists():
        raise ValueError("staging or backup already exists: recover the previous publish before continuing")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        stage.mkdir()
        for name in names:
            shutil.copytree(source / name, stage / name)
        if validate(stage) != names:
            raise ValueError("the copied set does not match the source")
        if dest.exists():
            dest.rename(backup)
        try:
            stage.rename(dest)
        except BaseException:
            if backup.exists():
                backup.rename(dest)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    except BaseException:
        if stage.exists():
            shutil.rmtree(stage)
        raise
    return names


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print(__doc__)
        return 2
    names = publish(*args)
    print(f"{len(names)} tables published to {args[1]}: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
