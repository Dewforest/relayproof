"""Run a trusted CSV-to-JSON program against the saved synthetic examples."""

import json
import subprocess

from .cases import SMOKE
from .policy import POLICY, decide
from .probes import encode


def apply(command, rows):
    result = subprocess.run(command, input=encode(rows), encoding="utf-8", check=True,
                            stdout=subprocess.PIPE, timeout=15)
    actual = json.loads(result.stdout)
    if not isinstance(actual, list) or not all(
        isinstance(row, list) and all(isinstance(cell, str) for cell in row) for row in actual
    ):
        raise ValueError("Importer must print a JSON array of arrays of strings")
    return dict(passed=actual == rows, expected=rows, actual=actual)


def run_check(data, service, command):
    candidates = [
        (digest, entry) for digest, entry in data["artifacts"].items()
        if entry.get("service") == service and entry.get("family") == "current"
        and entry.get("kind") == "incident"
    ]
    smoke = apply(command, SMOKE)
    replay = digest = None
    if len(candidates) == 1:
        digest, witness = candidates[0]
        replay = apply(command, witness["proof"]["minimal"]["expected"])
    action, why, remedy = decide(smoke, replay, POLICY)
    return dict(service=service, action=action, reason=why, next=remedy,
                fixture=digest, smoke=smoke, replay=replay)
