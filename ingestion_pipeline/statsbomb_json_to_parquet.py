#!/usr/bin/env python3
"""Convert StatsBomb Open Data JSON files into nested Parquet files.

Run from ingestion_pipeline; defaults resolve to repository data/data and
data/parquet regardless of the current working directory.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

DATASETS = ("matches", "events", "lineups", "three-sixty")
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_records(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        records = data
    elif isinstance(data, dict):
        records = [data]
    else:
        raise ValueError(f"Expected JSON object/array, got {type(data).__name__}")
    if not all(isinstance(x, dict) for x in records):
        raise ValueError("Expected each record to be a JSON object")
    return records


def convert(
    source: Path,
    input_root: Path,
    output_root: Path,
    compression: str | None,
    overwrite: bool,
) -> tuple[int, Path, bool]:
    relative = source.relative_to(input_root)
    destination = (output_root / relative).with_suffix(".parquet")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not overwrite:
        return 0, destination, False

    records = read_records(source)
    table = pa.Table.from_pylist(records) if records else pa.table({})
    table = table.append_column(
        "source_file",
        pa.array([relative.as_posix()] * table.num_rows, type=pa.string()),
    )
    pq.write_table(table, destination, compression=compression, use_dictionary=True)
    return len(records), destination, True


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert StatsBomb JSON to Parquet")
    parser.add_argument("--input", type=Path, default=PROJECT_ROOT / "data" / "data")
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data" / "parquet"
    )
    parser.add_argument(
        "--compression", choices=("zstd", "snappy", "gzip", "none"), default="zstd"
    )
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Stop at first error")
    args = parser.parse_args()

    input_root = args.input.resolve()
    output_root = args.output.resolve()
    if not input_root.is_dir():
        parser.error(f"Input directory does not exist: {input_root}")

    files = []
    comp = input_root / "competitions.json"
    if comp.is_file():
        files.append(comp)
    for dataset in DATASETS:
        folder = input_root / dataset
        if folder.is_dir():
            files.extend(folder.rglob("*.json"))
    files = sorted(set(files))
    if not files:
        parser.error(f"No StatsBomb JSON files found under {input_root}")

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    compression = None if args.compression == "none" else args.compression
    total_records = failures = written = 0
    logging.info("Discovered %d JSON files", len(files))
    for i, source in enumerate(files, 1):
        try:
            count, dest, did_write = convert(
                source, input_root, output_root, compression, args.overwrite
            )
            total_records += count
            written += int(did_write)
            logging.info(
                "[%d/%d] %s -> %s (%s records)",
                i,
                len(files),
                source,
                dest,
                count if did_write else "skipped",
            )
        except Exception as exc:
            failures += 1
            logging.exception("Failed converting %s: %s", source, exc)
            if args.strict:
                return 1
    logging.info(
        "Done: written=%d, records=%d, failures=%d, output=%s",
        written,
        total_records,
        failures,
        output_root,
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
