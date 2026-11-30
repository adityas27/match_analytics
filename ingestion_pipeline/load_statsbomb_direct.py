#!/usr/bin/env python3
"""Load StatsBomb Parquet directly into the project's Django/PostgreSQL tables.

Requires: Django project settings, duckdb, psycopg 3.
This loader refuses to run if any target table already contains rows. It does not
create staging tables and does not delete existing data. Use a fresh/empty DB.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import django
import duckdb
from django.apps import apps
from psycopg.types.json import Jsonb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

DATASETS = {
    "matches": "matches",
    "events": "events",
    "lineups": "lineups",
    "three_sixty": "three-sixty",
}


def json_safe(v):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, timedelta):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dict):
        return {str(k): json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [json_safe(x) for x in v]
    # DuckDB may return numpy/Arrow scalar-like objects.
    if hasattr(v, "item"):
        try:
            return json_safe(v.item())
        except Exception:
            pass
    return str(v)


def obj(v):
    return v if isinstance(v, dict) else {}


def getid(v, *keys):
    if isinstance(v, dict):
        for k in keys:
            if v.get(k) is not None:
                return v[k]
    return None


def text(v):
    return "" if v is None else str(v)


def as_int(v):
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def as_bool(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        s = v.lower().strip()
        if s in ("true", "1", "yes"):
            return True
        if s in ("false", "0", "no"):
            return False
    return None


def as_date(v):
    if not v:
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def as_time(v):
    if not v:
        return None
    if isinstance(v, time):
        return v
    # StatsBomb timestamps are match-relative HH:MM:SS.mmm.
    try:
        return time.fromisoformat(str(v))
    except ValueError:
        try:
            sec = float(v)
            sec = max(0, sec)
            return time(
                hour=int(sec // 3600) % 24,
                minute=int(sec // 60) % 60,
                second=int(sec) % 60,
                microsecond=int((sec % 1) * 1_000_000),
            )
        except (TypeError, ValueError):
            return None


def read_parquet(path: Path, batch_size: int):
    """Yield dict rows with bounded Python memory, one file at a time."""
    con = duckdb.connect(":memory:")
    try:
        p = str(path.resolve()).replace("'", "''")
        cur = con.execute(f"SELECT * FROM read_parquet('{p}')")
        names = [d[0] for d in cur.description]
        while True:
            batch = cur.fetchmany(batch_size)
            if not batch:
                break
            for vals in batch:
                yield dict(zip(names, vals))
    finally:
        con.close()


def discover(root: Path):
    files = []
    comp = root / "competitions.parquet"
    if comp.is_file():
        files.append(("competitions", comp))
    for key, folder in DATASETS.items():
        d = root / folder
        if d.exists():
            files.extend((key, p) for p in sorted(d.rglob("*.parquet")))
    return files


def model_for(app_label, name):
    try:
        return apps.get_model(app_label, name)
    except LookupError as e:
        raise RuntimeError(
            f"Cannot find {app_label}.{name}; pass --app-label matching your Django app"
        ) from e


def model_fields(model, names):
    out = []
    for name in names:
        f = model._meta.get_field(name)
        out.append(f)
    return out


def copy_rows(conn, model, field_names, rows):
    """COPY into the actual Django table; rows are tuples in field_names order."""
    fields = model_fields(model, field_names)
    table = '"' + model._meta.db_table.replace('"', '""') + '"'
    columns = ",".join('"' + f.column.replace('"', '""') + '"' for f in fields)
    sql = f"COPY {table} ({columns}) FROM STDIN"
    n = 0
    with conn.cursor() as cur, cur.copy(sql) as cp:
        for row in rows:
            cp.write_row(row)
            n += 1
    return n


def insert_refs(model, records, batch_size):
    """Insert reference models using Django bulk_create, then return external_id->pk."""
    external_ids = list(records.keys())
    if not external_ids:
        return {}
    objects = []
    for ext, values in records.items():
        objects.append(model(external_id=int(ext), **values))
    for i in range(0, len(objects), batch_size):
        model.objects.bulk_create(objects[i : i + batch_size], batch_size=batch_size)
    return dict(
        model.objects.filter(external_id__in=external_ids).values_list(
            "external_id", "pk"
        )
    )


def ensure_empty(models):
    nonempty = []
    for name, model in models.items():
        count = model.objects.count()
        if count:
            nonempty.append(f"{name}={count}")
    if nonempty:
        raise RuntimeError(
            "Target tables are not empty ("
            + ", ".join(nonempty)
            + "). Use a fresh database; loader will not append or delete."
        )


def main():
    ap = argparse.ArgumentParser(
        description="Direct StatsBomb Parquet -> Django PostgreSQL loader (no staging)"
    )
    ap.add_argument(
        "--parquet-root", type=Path, default=PROJECT_ROOT / "data" / "parquet"
    )
    ap.add_argument(
        "--settings", default=os.getenv("DJANGO_SETTINGS_MODULE", "config.settings")
    )
    ap.add_argument(
        "--app-label",
        default=os.getenv("STATSBOMB_APP_LABEL", "football"),
        help="Django app label containing the supplied models",
    )
    ap.add_argument("--batch-size", type=int, default=500)
    ap.add_argument("--limit-files", type=int, help="For a small test run")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    if args.batch_size < 1:
        ap.error("--batch-size must be positive")
    os.environ["DJANGO_SETTINGS_MODULE"] = args.settings
    django.setup()

    M = {
        n: model_for(args.app_label, n)
        for n in (
            "Competition",
            "Season",
            "Team",
            "Player",
            "Match",
            "MatchPlayer",
            "MatchEvent",
            "Match360Frame",
        )
    }
    root = args.parquet_root.resolve()
    if not root.is_dir():
        ap.error(f"Parquet root missing: {root}")
    files = discover(root)
    if args.limit_files:
        files = files[: args.limit_files]
    if not files:
        ap.error(f"No Parquet files found under {root}")
    logging.info("Found %d Parquet files", len(files))
    if args.dry_run:
        for ds, p in files:
            print(f"{ds}\t{p.relative_to(root)}")
        return 0

    ensure_empty(M)
    from django.core.management.color import no_style
    from django.db import connection, transaction

    connection.ensure_connection()

    with transaction.atomic():
        pg = connection.connection  # underlying psycopg connection

        # Build small reference dictionaries from source Parquet. Entity sets are
        # deduplicated by StatsBomb external ID, never by display name.
        comps, seasons, teams, players = {}, {}, {}, {}
        comp_files = [p for ds, p in files if ds == "competitions"]
        match_files = [p for ds, p in files if ds == "matches"]
        lineup_files = [p for ds, p in files if ds == "lineups"]
        # competitions.json contains one competition-season row per entry.
        for p in comp_files:
            for r in read_parquet(p, args.batch_size):
                cid = as_int(r.get("competition_id"))
                sid = as_int(r.get("season_id"))
                if cid is not None:
                    comps.setdefault(
                        cid,
                        dict(
                            name=text(r.get("competition_name")),
                            country_name=text(r.get("country_name")),
                            gender=text(r.get("competition_gender")),
                            international=as_bool(r.get("competition_international")),
                            youth=as_bool(r.get("competition_youth")),
                            raw_data=json_safe(r),
                        ),
                    )
                if sid is not None:
                    seasons.setdefault(
                        sid,
                        dict(name=text(r.get("season_name")), raw_data=json_safe(r)),
                    )
        for p in match_files:
            for r in read_parquet(p, args.batch_size):
                comp, season = obj(r.get("competition")), obj(r.get("season"))
                cid = as_int(
                    getid(comp, "id", "competition_id") or r.get("competition_id")
                )
                sid = as_int(getid(season, "id", "season_id") or r.get("season_id"))
                if cid is not None:
                    comps.setdefault(
                        cid,
                        dict(
                            name=text(comp.get("name") or r.get("competition_name")),
                            country_name=text(r.get("country_name")),
                            gender=text(r.get("competition_gender")),
                            international=as_bool(r.get("competition_international")),
                            youth=as_bool(r.get("competition_youth")),
                            raw_data=json_safe(comp or r),
                        ),
                    )
                if sid is not None:
                    seasons.setdefault(
                        sid,
                        dict(
                            name=text(season.get("name") or r.get("season_name")),
                            raw_data=json_safe(season or r),
                        ),
                    )
                for side in ("home_team", "away_team"):
                    t = obj(r.get(side))
                    tid = as_int(getid(t, "id", "team_id") or r.get(side + "_team_id"))
                    if tid is not None:
                        teams.setdefault(
                            tid,
                            dict(
                                name=text(t.get("name") or r.get(side + "_team_name")),
                                gender=text(t.get("gender")),
                                country_name=text(
                                    obj(t.get("country")).get("name")
                                    or t.get("country_name")
                                ),
                                raw_data=json_safe(t),
                            ),
                        )
        for p in lineup_files:
            for r in read_parquet(p, args.batch_size):
                tid = as_int(r.get("team_id"))
                if tid is not None:
                    teams.setdefault(
                        tid,
                        dict(
                            name=text(r.get("team_name")),
                            gender="",
                            country_name="",
                            raw_data=json_safe(r),
                        ),
                    )
                lineup = r.get("lineup") or []
                if isinstance(lineup, list):
                    for pl in lineup:
                        pl = obj(pl)
                        pid = as_int(pl.get("player_id"))
                        if pid is not None:
                            country = obj(pl.get("country"))
                            players.setdefault(
                                pid,
                                dict(
                                    name=text(pl.get("player_name")),
                                    nickname=text(pl.get("player_nickname")),
                                    country_name=text(country.get("name")),
                                    raw_data=json_safe(pl),
                                ),
                            )
        logging.info(
            "Reference entities: competitions=%d seasons=%d teams=%d players=%d",
            len(comps),
            len(seasons),
            len(teams),
            len(players),
        )

        # Insert parent entities before any FK-dependent rows.
        comp_pk = insert_refs(M["Competition"], comps, args.batch_size)
        season_pk = insert_refs(M["Season"], seasons, args.batch_size)
        team_pk = insert_refs(M["Team"], teams, args.batch_size)
        player_pk = insert_refs(M["Player"], players, args.batch_size)
        logging.info("Inserted reference tables")

        # Matches direct COPY into final Match table.
        def match_rows():
            for p in match_files:
                for r in read_parquet(p, args.batch_size):
                    c, s = obj(r.get("competition")), obj(r.get("season"))
                    h, a = obj(r.get("home_team")), obj(r.get("away_team"))
                    mid = as_int(r.get("match_id"))
                    cid = as_int(c.get("competition_id") or r.get("competition_id"))
                    sid = as_int(s.get("season_id") or r.get("season_id"))
                    hid = as_int(h.get("home_team_id") or r.get("home_team_id"))
                    aid = as_int(a.get("away_team_id") or r.get("away_team_id"))
                    if None in (mid, cid, sid, hid, aid):
                        raise ValueError(
                            f"Missing required match key in {p}: match={mid} comp={cid} season={sid} teams={hid},{aid}"
                        )
                    yield (
                        mid,
                        comp_pk[cid],
                        season_pk[sid],
                        team_pk[hid],
                        team_pk[aid],
                        as_date(r.get("match_date")),
                        as_time(r.get("kick_off")),
                        as_int(r.get("home_score")),
                        as_int(r.get("away_score")),
                        text(r.get("match_status")),
                        text(r.get("match_status_360")),
                        as_int(r.get("match_week")),
                        Jsonb(json_safe(r)),
                        text(r.get("source_file")),
                    )

        n = copy_rows(
            pg,
            M["Match"],
            [
                "external_id",
                "competition",
                "season",
                "home_team",
                "away_team",
                "match_date",
                "kick_off",
                "home_score",
                "away_score",
                "match_status",
                "match_status_360",
                "match_week",
                "raw_data",
                "source_path",
            ],
            match_rows(),
        )
        logging.info("Copied %d matches", n)
        match_pk = dict(M["Match"].objects.values_list("external_id", "pk"))

        # MatchPlayer rows direct COPY from lineup player arrays.
        def mp_rows():
            for p in lineup_files:
                match_id = as_int(p.stem)
                if match_id is None or match_id not in match_pk:
                    continue
                for r in read_parquet(p, args.batch_size):
                    tid = as_int(r.get("team_id"))
                    lineup = r.get("lineup") or []
                    if tid is None or not isinstance(lineup, list):
                        continue
                    for pl in lineup:
                        pl = obj(pl)
                        pid = as_int(pl.get("player_id"))
                        if pid is None or pid not in player_pk:
                            continue
                        yield (
                            match_pk[match_id],
                            team_pk[tid],
                            player_pk[pid],
                            as_int(pl.get("jersey_number")),
                            Jsonb(json_safe(pl.get("cards") or [])),
                            Jsonb(json_safe(pl.get("positions") or [])),
                            Jsonb(json_safe(pl)),
                        )

        n = copy_rows(
            pg,
            M["MatchPlayer"],
            [
                "match",
                "team",
                "player",
                "jersey_number",
                "cards",
                "positions",
                "raw_data",
            ],
            mp_rows(),
        )
        logging.info("Copied %d match-player rows", n)

        event_files = [p for ds, p in files if ds == "events"]

        def event_rows():
            for p in event_files:
                mid = as_int(p.stem)
                if mid is None or mid not in match_pk:
                    continue
                for r in read_parquet(p, args.batch_size):
                    typ, team, player, poss_team = (
                        obj(r.get("type")),
                        obj(r.get("team")),
                        obj(r.get("player")),
                        obj(r.get("possession_team")),
                    )
                    uid = r.get("id") or r.get("event_uuid")
                    if not uid:
                        continue
                    tid = as_int(getid(team, "id") or r.get("team_id"))
                    pid = as_int(getid(player, "id") or r.get("player_id"))
                    yield (
                        str(uid),
                        match_pk[mid],
                        as_int(r.get("index")) or 0,
                        as_int(r.get("period")),
                        as_time(r.get("timestamp")),
                        as_int(r.get("minute")),
                        as_int(r.get("second")),
                        as_int(getid(typ, "id") or r.get("event_type_id")),
                        text(typ.get("name") or r.get("event_type_name")),
                        team_pk.get(tid),
                        player_pk.get(pid),
                        as_int(r.get("possession")),
                        as_int(getid(poss_team, "id") or r.get("possession_team_id")),
                        Jsonb(json_safe(r.get("location")))
                        if r.get("location") is not None
                        else None,
                        Jsonb(json_safe(r)),
                        Jsonb(json_safe(r)),
                    )

        n = copy_rows(
            pg,
            M["MatchEvent"],
            [
                "external_id",
                "match",
                "event_index",
                "period",
                "timestamp",
                "minute",
                "second",
                "event_type_id",
                "event_type_name",
                "team",
                "player",
                "possession",
                "possession_team_id",
                "location",
                "payload",
                "raw_data",
            ],
            event_rows(),
        )
        logging.info("Copied %d events", n)

        frame_files = [p for ds, p in files if ds == "three_sixty"]

        def frame_rows():
            for p in frame_files:
                mid = as_int(p.stem)
                if mid is None or mid not in match_pk:
                    continue
                for r in read_parquet(p, args.batch_size):
                    uid = r.get("event_uuid") or r.get("id")
                    if not uid:
                        continue
                    yield (
                        str(uid),
                        match_pk[mid],
                        Jsonb(json_safe(r.get("visible_area") or [])),
                        Jsonb(json_safe(r.get("freeze_frame") or [])),
                        Jsonb(json_safe(r)),
                    )

        n = copy_rows(
            pg,
            M["Match360Frame"],
            ["event_uuid", "match", "visible_area", "freeze_frame", "raw_data"],
            frame_rows(),
        )
        logging.info("Copied %d 360 frames", n)

        for model_name in ("Match", "MatchPlayer", "MatchEvent", "Match360Frame"):
            for statement in connection.ops.sequence_reset_sql(
                no_style(), [M[model_name]]
            ):
                with connection.cursor() as cursor:
                    cursor.execute(statement)

        logging.info(
            "Load complete. Run Django checks and validate counts before adding analytical indexes."
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        logging.exception("StatsBomb direct load failed")
        sys.exit(1)
