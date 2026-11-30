import os
import sys
from pathlib import Path

import django
from django.apps import apps
from django.db import connection

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

Match = apps.get_model("football", "Match")
Match360Frame = apps.get_model("football", "Match360Frame")
MatchEvent = apps.get_model("football", "MatchEvent")
MatchPlayer = apps.get_model("football", "MatchPlayer")


def create_index(model, name, columns):
    table = connection.ops.quote_name(model._meta.db_table)
    cols = ", ".join(connection.ops.quote_name(c) for c in columns)
    index_name = connection.ops.quote_name(name)

    sql = f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {index_name} ON {table} ({cols})"

    print(f"Creating {name}...")
    with connection.cursor() as cursor:
        cursor.execute(sql)
    print(f"Created {name}")


# Matches
create_index(Match, "idx_match_comp_date", ["competition_id", "match_date"])

# Events: most important for match timeline queries
create_index(MatchEvent, "idx_event_match_index", ["match_id", "event_index"])
create_index(
    MatchEvent, "idx_event_match_period_time", ["match_id", "period", "timestamp"]
)
create_index(MatchEvent, "idx_event_match_type", ["match_id", "event_type_id"])
create_index(MatchEvent, "idx_event_player_match", ["player_id", "match_id"])

# Lineups
create_index(MatchPlayer, "idx_matchplayer_match_team", ["match_id", "team_id"])

# 360 frames
create_index(Match360Frame, "idx_360_match", ["match_id"])

print("Index creation finished.")
