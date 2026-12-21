#!/usr/bin/env python3
"""Shrink the processed climate CSVs without changing what the API serves.

Each RCP source file starts in 1950, and the importer labels every year up to
2020 "historical", so each historical value was stored once per RCP run, with
slightly different numbers. The API already averages those rows when it loads
the data (real_climate._dedupe_rows); this writes the averages to the file.
Values are also rounded: they were float32 printed with 16 digits, and the API
rounds to 2 decimals (sea level: 3 decimals of metres, i.e. 0.1 cm).

Columns and row order stay as they were, so the import scripts keep working.

Usage (from the backend root):
    python scripts/compact_climate_values.py
    python scripts/precompute_district_timeseries.py
"""

from __future__ import annotations

import argparse
import csv
import gzip
import math
import os
import tempfile
from pathlib import Path

PROCESSED_DIR = Path(__file__).resolve().parents[1] / "app" / "data" / "processed"
VALUE_DECIMALS = 3


def _open(path: Path, mode: str):
    if path.suffix == ".gz":
        return gzip.open(path, mode + "t", encoding="utf-8", newline="", compresslevel=9)
    return path.open(mode, encoding="utf-8", newline="")


def format_value(value: float) -> str:
    text = f"{value:.{VALUE_DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def compact(path: Path, key_columns: tuple[str, ...]) -> tuple[int, int]:
    """Average rows that share key_columns and round every value."""
    with _open(path, "r") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows: list[dict[str, str]] = []
        sums: list[list[float]] = []
        index: dict[tuple[str, ...], int] = {}
        read = 0
        for row in reader:
            read += 1
            key = tuple(row[column] for column in key_columns)
            value = float(row["value"])
            position = index.get(key)
            if position is None:
                index[key] = len(rows)
                rows.append(row)
                sums.append([value])
            else:
                sums[position].append(value)

    descriptor, temp_name = tempfile.mkstemp(dir=path.parent, suffix=path.suffix)
    os.close(descriptor)
    temp_path = Path(temp_name)
    try:
        with _open(temp_path, "w") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            for row, values in zip(rows, sums):
                row["value"] = format_value(math.fsum(values) / len(values))
                writer.writerow(row)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)
    return read, len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    args = parser.parse_args()

    targets = (
        ("climate_yearly_values.csv.gz", ("district_id", "variable", "year", "scenario", "percentile")),
        ("climate_period_values.csv", ("district_id", "variable", "period", "scenario", "percentile")),
    )
    for name, key_columns in targets:
        path = args.processed_dir / name
        before = path.stat().st_size
        read, written = compact(path, key_columns)
        after = path.stat().st_size
        print(
            f"{name}: {read:,} -> {written:,} rows, "
            f"{before / 1e6:.1f} MB -> {after / 1e6:.1f} MB"
        )


if __name__ == "__main__":
    main()
