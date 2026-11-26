"""Report current storage and optionally time a pilot command, without deleting data.

    python storage_report.py ROOT [-- COMMAND ...]
ROOT may be the mounted Sprinklers folder in Colab or a local copy. Disk free
space from a Drive mount is not the owner's quota: check that separately.
"""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


def measure(root):
    root = Path(root)
    result = {}
    for name in ("raw", "processed", "metrics"):
        folder = root / name
        result[name] = None if not folder.exists() else sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    result["disk_free_bytes"] = shutil.disk_usage(root).free
    return result


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    root = Path(sys.argv[1])
    before = measure(root)
    command = sys.argv[3:] if len(sys.argv) > 2 and sys.argv[2] == "--" else []
    if len(sys.argv) > 2 and not command:
        raise SystemExit(__doc__)
    result = {"before_bytes": before, "owner_quota": "Check in the Google account that owns the files; mounted disk free is not Drive quota."}
    if command:
        start = time.monotonic()
        completed = subprocess.run(command, check=False)
        result.update(seconds=round(time.monotonic() - start, 2), exit_code=completed.returncode, after_bytes=measure(root))
    print(json.dumps(result, indent=2))
    return result.get("exit_code", 0)


if __name__ == "__main__":
    raise SystemExit(main())
