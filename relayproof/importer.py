"""Executable CSV import targets for the reproducible regression lab."""

import csv
import io
import json
import sys


def import_rows(mode: str, text: str) -> list[list[str]]:
    if mode == "split":
        return [line.split(",") for line in text.splitlines()]
    if mode == "lines":
        return [next(csv.reader([line])) for line in text.splitlines() if line]
    data = list(csv.reader(io.StringIO(text, newline="")))
    if mode == "compact":
        return [[cell for cell in row if cell] for row in data]
    if mode == "unquote":
        return [[cell.replace('"', '') for cell in row] for row in data]
    if mode == "truncate":
        return [row[:-1] for row in data]
    if mode == "standard":
        return data
    raise ValueError(f"Unknown importer {mode}")


if __name__ == "__main__":
    print(json.dumps(import_rows(sys.argv[1], sys.stdin.read()), ensure_ascii=False))
