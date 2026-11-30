"""Pipeline mutation-testing harness.

Usage (from any folder):
    python data/pipeline/scripts/mutate.py MUTANTS.json [--tests tests/test_x.py ...]

MUTANTS.json is a list of {"id", "file", "old", "new", "note"}: `file` is relative to the repo root
(e.g. "data/pipeline/metrics/cell_recurrence.py") and `old` must appear exactly once in it.

What it does:
1. Copies `data/pipeline/` to a temporary folder that reproduces `<tmp>/data/pipeline/` and starts
   an empty git repo there (some notebook tests run `git rev-parse HEAD` and look for the notebook
   relative to the repo root). The real repo's files are never changed.
2. Runs the UNMUTATED copy first and requires it to pass (otherwise every mutant would look "killed").
3. Applies each mutant, runs the tests and classifies it:
     KILLED    at least one test failed on an assertion (AssertionError / "DID NOT RAISE")
     RUNTIME   there were only runtime or import errors: does NOT count as detected
     SURVIVED  every test passed: the test suite did not detect the mutant
Exits with code 0 only if every mutant is KILLED.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
ASSERTION_TYPES = {"AssertionError", "Failed"}


def run_pytest(workdir: Path, tests: list[str], junit: Path) -> tuple[int, str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-m", "pytest", *tests, "-q", "-p", "no:cacheprovider", f"--junitxml={junit}"]
    res = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True)
    return res.returncode, res.stdout + res.stderr


def failure_types(junit: Path) -> tuple[set[str], int]:
    """(exception types of the failures, number of collection/fixture errors)."""
    root = ET.parse(junit).getroot()
    types, errors = set(), 0
    for case in root.iter("testcase"):
        for f in case.findall("failure"):
            # pytest does not always fill in `type` (e.g. asserts with pytest.approx): fall back to the message
            types.add(f.get("type") or f.get("message", "").split(":")[0])
        errors += len(case.findall("error"))
    return types, errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mutants", type=Path)
    ap.add_argument("--tests", nargs="*", default=["tests"], help="pytest targets, relative to data/pipeline")
    args = ap.parse_args(argv)
    mutants = json.loads(args.mutants.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory(prefix="mutate_") as tmp:
        root = Path(tmp)
        shutil.copytree(REPO / "data" / "pipeline", root / "data" / "pipeline",
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        work = root / "data" / "pipeline"
        junit = root / "junit.xml"

        code, out = run_pytest(work, args.tests, junit)
        if code != 0:
            print("BASELINE FAILED (unmutated copy): the mutant results would not be reliable.")
            print(out[-3000:])
            return 2
        print(f"baseline OK: {out.strip().splitlines()[-1]}")

        results = []
        for m in mutants:
            target = root / m["file"]
            original = target.read_text(encoding="utf-8")
            if original.count(m["old"]) != 1:
                results.append((m["id"], "BAD", f"`old` appears {original.count(m['old'])}x"))
                continue
            if m["old"] == m["new"]:
                results.append((m["id"], "BAD", "old == new"))
                continue
            target.write_text(original.replace(m["old"], m["new"]), encoding="utf-8", newline="")
            try:
                code, out = run_pytest(work, args.tests, junit)
                if code == 0:
                    status, detail = "SURVIVED", ""
                else:
                    types, errors = failure_types(junit) if junit.exists() else (set(), 1)
                    if any(t in ASSERTION_TYPES or t.lstrip().startswith("assert") for t in types):
                        status, detail = "KILLED", ""
                    else:
                        status, detail = "RUNTIME", f"types={sorted(types)} errors={errors}"
            finally:
                target.write_text(original, encoding="utf-8", newline="")
            results.append((m["id"], status, detail or m.get("note", "")))

    width = max((len(r[0]) for r in results), default=2)
    for mid, status, detail in results:
        print(f"{status:9} {mid:{width}}  {detail if status != 'KILLED' else ''}")
    killed = sum(r[1] == "KILLED" for r in results)
    print(f"\n{killed}/{len(results)} mutants detected by an assertion")
    return 0 if killed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
