# StatsBomb ingestion pipeline

This directory contains explicit command-line tools for working with the
StatsBomb Open Data files in this repository. Commands are intended to be run
from `ingestion_pipeline`; none runs automatically during application startup,
migrations, or tests.

## Pipeline flow

```text
StatsBomb JSON files
        |
        +--> inspect / count records (dry-run; no database writes)
        |
        +--> [optional] convert JSON to Parquet
                  |
                  +--> load Parquet into Django's normalized tables
                  |      (direct load; destination tables must be empty)
                  |
                  +--> create optional query indexes
                  |
                  +--> OR load JSON into PostgreSQL raw landing tables
                         (restartable staging only; no normalized promotion)
```

The Parquet-to-Django loader and the JSON-to-raw-staging loader are separate
destinations. Choose one for a given workflow: raw staging does not feed the
direct loader, and it does not populate the Django domain tables. The direct
loader is a one-time load into an empty set of target tables; it is not an
incremental or resume-capable importer.

## Files and responsibilities

| File | Purpose |
| --- | --- |
| `statsbomb_json_to_parquet.py` | Convert source JSON files to Parquet while retaining the input directory layout and recording each source filename. |
| `ingest_statsbomb_stage.py` | Stream source JSON records to PostgreSQL raw landing tables with per-file status and restart-safe retries. |
| `load_statsbomb_direct.py` | Load Parquet files directly into the project's Django football models. |
| `index_tables.py` | Explicitly create optional indexes for common match, event, lineup, and 360 queries. |

## Prerequisites and setup

Run these commands in PowerShell, starting in this directory:

```powershell
uv sync --project ..
if (-not (Test-Path ..\.env)) { Copy-Item ..\.env.example ..\.env }
```

Configure `..\.env` for the PostgreSQL database used by the Django project.
Use a unique local `SECRET_KEY` and the correct database name, user, password,
host, and port. The Django tools use `config.settings` from the repository and
load that root `.env` automatically. Do not commit `.env` or put credentials
directly in commands or this README.

The scripts resolve their default Parquet input/output locations relative to
the repository, not the current working directory. Source JSON is expected at
`..\data\data`, with this StatsBomb layout:

```text
data\data\
  competitions.json
  matches\<competition_id>\<season_id>.json
  events\<match_id>.json
  lineups\<match_id>.json
  three-sixty\<match_id>.json
```

All commands below are launched from `ingestion_pipeline`. `uv run --project
..` selects the repository's dependencies while keeping the working directory
here.

## 1. Inspect source files

Start with the dry-run. It reads and counts records but does not connect to or
write to PostgreSQL:

```powershell
uv run --project .. python ingest_statsbomb_stage.py --root ..\data\data --dry-run --limit-files 5
```

This lists the discovered dataset files, validates/parses their top-level
records, and reports a record count. Omit `--limit-files 5` to inspect the
complete dataset.

## 2. Optional JSON-to-Parquet conversion

The converter defaults to `..\data\data` as input and `..\data\parquet` as
output, independent of the current directory:

```powershell
uv run --project .. python statsbomb_json_to_parquet.py
```

Specify other locations explicitly if needed:

```powershell
uv run --project .. python statsbomb_json_to_parquet.py --input ..\data\data --output ..\data\parquet
```

Existing Parquet files are skipped unless `--overwrite` is supplied. Conversion
does not write to PostgreSQL. `--strict` stops at the first conversion error;
without it the script reports all failures and exits nonzero if any occurred.

## 3A. Load JSON into raw PostgreSQL staging tables

This is the resumable raw landing path. Set a PostgreSQL connection URL in the
current PowerShell session, then dry-run first:

```powershell
$env:STATSBOMB_DATABASE_URL = "postgresql://user:password@localhost:5432/dbname"
uv run --project .. python ingest_statsbomb_stage.py --root ..\data\data --dry-run --limit-files 5
```

Only after reviewing the dry-run, explicitly start a limited staging import:

```powershell
uv run --project .. python ingest_statsbomb_stage.py --root ..\data\data --limit-files 5
```

For a complete import, omit the file limit:

```powershell
uv run --project .. python ingest_statsbomb_stage.py --root ..\data\data
```

Optional `--dataset` values are `competitions`, `matches`, `events`, `lineups`,
and `three_sixty`. `--hash-files` computes SHA-256 at the cost of another full
read of every source file. The script creates `sb_ingest_file` and
`sb_raw_record`; completed files are skipped if their size and modification
time have not changed. A failed file can be safely retried by running the same
explicit command again.

This staging step does **not** promote raw records into Django models. Keep
database credentials out of shell history where possible; use a secure
environment-variable mechanism for persistent configuration.

## 3B. Load Parquet into Django's normalized tables

This is an alternative to raw staging. First apply the project's Django
migrations from this directory:

```powershell
uv run --project .. python ..\manage.py migrate
```

The loader's dry-run lists the Parquet files it would process. It does not
write to the database:

```powershell
uv run --project .. python load_statsbomb_direct.py --dry-run
```

Before a real load, use a dedicated database where all eight target model
tables are empty (`Competition`, `Season`, `Team`, `Player`, `Match`,
`MatchPlayer`, `MatchEvent`, and `Match360Frame`). The loader checks this and
refuses to proceed if any target table contains rows. It does not delete
existing records. It wraps promotion in a transaction; a failed transaction
is rolled back. `--limit-files` is only suitable for a disposable test
database, because a partial successful load makes the target tables non-empty
and blocks a subsequent run.

After confirming the target database and dry-run output, explicitly invoke:

```powershell
uv run --project .. python load_statsbomb_direct.py
```

The default settings and app label are `config.settings` and `football`; use
`--settings` or `--app-label` only when intentionally targeting another Django
configuration. The default Parquet root is `..\data\parquet`.

## 4. Optional indexes and validation

After a successful normalized load, run Django's checks:

```powershell
uv run --project .. python ..\manage.py check
```

Index creation is a separate, explicit operation. It uses PostgreSQL
`CREATE INDEX CONCURRENTLY` and does not run as part of the loader:

```powershell
uv run --project .. python index_tables.py
```

Review the command output and confirm the expected row counts in the target
database before using the imported data.

## Safety and operational notes

- No full-dataset ingestion, database writes, or index creation is triggered
  automatically by this directory, the Django app, or the test suite.
- Always inspect the paths, selected dataset, database, and dry-run output
  before running a write command.
- The raw staging loader only replaces rows belonging to a file it is
  explicitly retrying; its file transaction keeps raw rows and completion
  status consistent.
- The direct loader is for an empty target schema only. It is not safe to use
  as an incremental append or resume operation.
- Do not point either loader at a production database until its target and
  expected impact have been independently confirmed.
