"""Resumable StatsBomb JSON -> PostgreSQL raw landing tables.

This is Step 2's durable first landing stage. It does not yet promote records
into the project's normalized Django tables; that is the following relational
promotion step. It is intentionally restartable and memory-bounded.

Requirements:
    pip install "psycopg[binary]" ijson

Example (PowerShell):
    $env:STATSBOMB_DATABASE_URL = "postgresql://user:password@localhost:5432/dbname"
    uv run --project .. python ingest_statsbomb_stage.py --root ..\\data\\data --dry-run
    uv run --project .. python ingest_statsbomb_stage.py --root ..\\data\\data

Use --help for options. The script creates `sb_ingest_file` and `sb_raw_record`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

try:
    import ijson
    import psycopg
    from psycopg.types.json import Jsonb
except ImportError as exc:
    raise SystemExit(
        "Missing dependency. Install with: pip install 'psycopg[binary]' ijson"
    ) from exc


DATASET_DIRS = {
    "events": "events",
    "lineups": "lineups",
    "matches": "matches",
    "three_sixty": "three-sixty",
}

DDL = """
CREATE TABLE IF NOT EXISTS sb_ingest_file (
    id BIGSERIAL PRIMARY KEY,
    source_path TEXT NOT NULL UNIQUE,
    dataset TEXT NOT NULL,
    file_size BIGINT NOT NULL,
    mtime_ns BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    records_seen BIGINT NOT NULL DEFAULT 0,
    sha256 TEXT,
    error_message TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS sb_raw_record (
    id BIGSERIAL PRIMARY KEY,
    dataset TEXT NOT NULL,
    source_path TEXT NOT NULL,
    record_index BIGINT NOT NULL,
    match_external_id BIGINT,
    payload JSONB NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_path, record_index)
);
CREATE INDEX IF NOT EXISTS sb_raw_record_dataset_match_idx
    ON sb_raw_record (dataset, match_external_id);
"""


def dataset_for_path(root: Path, path: Path) -> str:
    rel = path.relative_to(root)
    first = rel.parts[0]
    if first == "competitions.json":
        return "competitions"
    for dataset, folder in DATASET_DIRS.items():
        if first == folder:
            return dataset
    raise ValueError(f"Unrecognized source file path: {path}")


def discover_files(root: Path) -> list[Path]:
    files: list[Path] = []
    competitions = root / "competitions.json"
    if competitions.is_file():
        files.append(competitions)
    for folder in DATASET_DIRS.values():
        base = root / folder
        if base.exists():
            files.extend(p for p in base.rglob("*.json") if p.is_file())
    return sorted(files)


def match_id_from_path(dataset: str, path: Path) -> int | None:
    if dataset in {"events", "lineups", "three_sixty"}:
        try:
            return int(path.stem)
        except ValueError:
            return None
    return None


def iter_records(path: Path) -> Iterator[dict[str, Any]]:
    """Stream top-level JSON array objects; handle a single top-level object too."""
    with path.open("rb") as f:
        first = b""
        while True:
            byte = f.read(1)
            if not byte or byte not in b" \t\r\n":
                first = byte
                break
        f.seek(0)
        if first == b"[":
            for item in ijson.items(f, "item"):
                if isinstance(item, dict):
                    yield item
                else:
                    raise ValueError(
                        f"Expected object in top-level array, got {type(item).__name__}"
                    )
        else:
            obj = json.loads(f.read())
            if isinstance(obj, dict):
                yield obj
            elif isinstance(obj, list):
                for item in obj:
                    if not isinstance(item, dict):
                        raise ValueError(
                            f"Expected object in array, got {type(item).__name__}"
                        )
                    yield item
            else:
                raise ValueError(
                    f"Expected top-level object or array, got {type(obj).__name__}"
                )


def payload_match_id(
    dataset: str, payload: dict[str, Any], fallback: int | None
) -> int | None:
    if dataset in {"events", "lineups", "three_sixty"}:
        return fallback
    if dataset == "matches":
        value = payload.get("match_id")
        return int(value) if value is not None else None
    return None


def file_sha256(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def file_is_complete(
    conn: psycopg.Connection, path: Path, size: int, mtime_ns: int
) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, file_size, mtime_ns FROM sb_ingest_file WHERE source_path = %s",
            (str(path.resolve()),),
        )
        row = cur.fetchone()
    return bool(row and row[0] == "completed" and row[1] == size and row[2] == mtime_ns)


def upsert_file_status(
    conn: psycopg.Connection,
    *,
    path: Path,
    dataset: str,
    size: int,
    mtime_ns: int,
    status: str,
    records: int = 0,
    sha256: str | None = None,
    error: str = "",
    finished: bool = False,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO sb_ingest_file
                (source_path, dataset, file_size, mtime_ns, status, records_seen,
                 sha256, error_message, started_at, finished_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s,
                       CASE WHEN %s = 'running' THEN now() ELSE NULL END,
                       CASE WHEN %s THEN now() ELSE NULL END, now())
               ON CONFLICT (source_path) DO UPDATE SET
                 dataset = EXCLUDED.dataset,
                 file_size = EXCLUDED.file_size,
                 mtime_ns = EXCLUDED.mtime_ns,
                 status = EXCLUDED.status,
                 records_seen = EXCLUDED.records_seen,
                 sha256 = COALESCE(EXCLUDED.sha256, sb_ingest_file.sha256),
                 error_message = EXCLUDED.error_message,
                 started_at = CASE WHEN EXCLUDED.status = 'running' THEN now()
                                  ELSE sb_ingest_file.started_at END,
                 finished_at = CASE WHEN %s THEN now() ELSE NULL END,
                 updated_at = now()""",
            (
                str(path.resolve()),
                dataset,
                size,
                mtime_ns,
                status,
                records,
                sha256,
                error,
                status,
                finished,
                finished,
            ),
        )


def ingest_one(
    conn: psycopg.Connection,
    root: Path,
    path: Path,
    *,
    dry_run: bool,
    compute_hash: bool,
) -> int:
    stat = path.stat()
    size, mtime_ns = stat.st_size, stat.st_mtime_ns
    dataset = dataset_for_path(root, path)
    source_path = str(path.resolve())

    if not dry_run and file_is_complete(conn, path, size, mtime_ns):
        print(f"SKIP completed: {path}")
        return 0

    print(
        f"{('DRY ' if dry_run else '')}INGEST {dataset}: {path} ({size / 1024**2:.1f} MiB)"
    )
    if dry_run:
        count = sum(1 for _ in iter_records(path))
        print(f"  records={count}")
        return count

    sha = file_sha256(path) if compute_hash else None
    fallback_match_id = match_id_from_path(dataset, path)
    count = 0

    # The file's raw records and completed checkpoint commit atomically.
    try:
        with conn.transaction():
            upsert_file_status(
                conn,
                path=path,
                dataset=dataset,
                size=size,
                mtime_ns=mtime_ns,
                status="running",
                records=0,
                sha256=sha,
            )
            with conn.cursor() as cur:
                # Remove prior partial data for this file before retrying.
                cur.execute(
                    "DELETE FROM sb_raw_record WHERE source_path = %s", (source_path,)
                )
                with cur.copy(
                    "COPY sb_raw_record (dataset, source_path, record_index, match_external_id, payload) FROM STDIN"
                ) as copy:
                    for idx, payload in enumerate(iter_records(path)):
                        copy.write_row(
                            (
                                dataset,
                                source_path,
                                idx,
                                payload_match_id(dataset, payload, fallback_match_id),
                                Jsonb(payload),
                            )
                        )
                        count += 1
            upsert_file_status(
                conn,
                path=path,
                dataset=dataset,
                size=size,
                mtime_ns=mtime_ns,
                status="completed",
                records=count,
                sha256=sha,
                finished=True,
            )
        print(f"  committed records={count}")
        return count
    except Exception as exc:
        conn.rollback()
        # Record failure outside the rolled-back transaction.
        with conn.transaction():
            upsert_file_status(
                conn,
                path=path,
                dataset=dataset,
                size=size,
                mtime_ns=mtime_ns,
                status="failed",
                records=count,
                sha256=sha,
                error=f"{type(exc).__name__}: {exc}"[:8000],
                finished=True,
            )
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Stream StatsBomb JSON into PostgreSQL raw landing tables."
    )
    parser.add_argument(
        "--root",
        required=True,
        help="StatsBomb data root containing competitions.json and folders",
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("STATSBOMB_DATABASE_URL"),
        help="PostgreSQL URL; default env STATSBOMB_DATABASE_URL",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Discover and count records; do not write to database",
    )
    parser.add_argument(
        "--limit-files",
        type=int,
        default=0,
        help="Process at most N files (0 = all), useful for smoke tests",
    )
    parser.add_argument(
        "--dataset",
        choices=["competitions", *DATASET_DIRS.keys()],
        help="Process only one dataset type",
    )
    parser.add_argument(
        "--hash-files",
        action="store_true",
        help="Compute SHA-256 for each file (extra SSD read)",
    )
    parser.add_argument(
        "--fail-fast", action="store_true", help="Stop on first file failure"
    )
    args = parser.parse_args()

    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        parser.error(f"Root directory does not exist: {root}")
    if not args.dry_run and not args.database_url:
        parser.error("Provide --database-url or set STATSBOMB_DATABASE_URL")

    files = discover_files(root)
    if args.dataset:
        files = [p for p in files if dataset_for_path(root, p) == args.dataset]
    if args.limit_files > 0:
        files = files[: args.limit_files]
    if not files:
        parser.error(f"No JSON files discovered under {root}")

    total_bytes = sum(p.stat().st_size for p in files)
    print(f"Root: {root}")
    print(f"Files discovered for this run: {len(files):,}")
    print(f"Total source size: {total_bytes / 1024**3:.2f} GiB")

    if args.dry_run:
        total_records = 0
        for path in files:
            try:
                total_records += ingest_one(
                    None, root, path, dry_run=True, compute_hash=False
                )  # type: ignore[arg-type]
            except Exception as exc:
                print(f"ERROR {path}: {exc}", file=sys.stderr)
                if args.fail_fast:
                    return 1
        print(f"Dry-run record count: {total_records:,}")
        return 0

    total_records = 0
    failures = 0
    started = time.monotonic()
    with psycopg.connect(args.database_url) as conn:
        with conn.transaction():
            conn.execute(DDL)
        for i, path in enumerate(files, 1):
            print(f"[{i}/{len(files)}]", end=" ")
            try:
                total_records += ingest_one(
                    conn, root, path, dry_run=False, compute_hash=args.hash_files
                )
            except Exception as exc:
                failures += 1
                print(f"ERROR {path}: {type(exc).__name__}: {exc}", file=sys.stderr)
                if args.fail_fast:
                    break
    elapsed = time.monotonic() - started
    print("\nRun summary")
    print(f"  files considered: {len(files):,}")
    print(f"  records committed this run: {total_records:,}")
    print(f"  failures: {failures:,}")
    print(f"  elapsed: {elapsed / 60:.1f} min")
    if failures:
        print("Review sb_ingest_file for failed files; rerunning is safe.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
