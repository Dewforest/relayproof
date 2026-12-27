"""Exercise an actual child process. Preserve the expected rows outside it."""

import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import time

from .cases import EXAMPLES


def encode(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows(rows)
    return stream.getvalue()


def probe(mode, rows):
    text = encode(rows)
    started = time.monotonic_ns()
    child = subprocess.run(
        [sys.executable, "-I", "-B", str(Path(__file__).with_name("importer.py")), mode],
        input=text, capture_output=True, timeout=4, check=True, encoding="utf-8",
    )
    actual = json.loads(child.stdout)
    return dict(mode=mode, csv=text, expected=rows, actual=actual, passed=rows == actual,
                ms=(time.monotonic_ns() - started) // 1_000_000)


def reduce_failure(mode, preferred):
    """Keep the smallest failure reachable by deleting whole rows, then fields."""
    runs = []
    for kind in dict.fromkeys([preferred, *EXAMPLES]):
        sample = [["Sam", "NY", "oak"], EXAMPLES[kind], ["Lee", "LA", "elm"]]
        runs.append(probe(mode, sample))
        if not runs[-1]["passed"]:
            break
    else:
        raise ValueError("No probe reproduced the complaint")
    first = best = runs[-1]
    while True:
        rows = best["expected"]
        variants = [rows[:i] + rows[i+1:] for i in range(len(rows)) if len(rows) > 1]
        for i, row in enumerate(rows):
            for j in range(len(row)):
                if len(row) > 1:
                    variants.append(rows[:i] + [row[:j] + row[j+1:]] + rows[i+1:])
        for candidate in variants:
            runs.append(probe(mode, candidate))
            if not runs[-1]["passed"]:
                best = runs[-1]
                break
        else:
            break
    clean = probe("standard", best["expected"])
    if not clean["passed"]:
        raise ValueError("Invalid witness: a known clean parser failed")
    return dict(kind=kind, original=first, minimal=best, control=clean, runs=runs)
