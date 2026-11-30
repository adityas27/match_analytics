from django.db.models import Count, F
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions
from rest_framework.response import Response

from .models import Match, MatchEvent, Season
from .serializers import MatchDetailSerializer, MatchSummarySerializer, SeasonSerializer


class SeasonListView(generics.ListAPIView):
    permission_classes = (permissions.AllowAny,)
    serializer_class = SeasonSerializer

    def get_queryset(self):
        return Season.objects.annotate(match_count=Count("match", distinct=True)).order_by(
            "name", "external_id"
        )


class SeasonDetailView(generics.RetrieveAPIView):
    permission_classes = (permissions.AllowAny,)
    serializer_class = SeasonSerializer
    lookup_field = "external_id"
    lookup_url_kwarg = "season_id"

    def get_queryset(self):
        return Season.objects.annotate(match_count=Count("match", distinct=True))


class SeasonMatchesView(generics.ListAPIView):
    permission_classes = (permissions.AllowAny,)
    serializer_class = MatchSummarySerializer

    def get_queryset(self):
        season = get_object_or_404(
            Season.objects.only("id"), external_id=self.kwargs["season_id"]
        )
        return (
            Match.objects.filter(season=season)
            .select_related("competition", "season", "home_team", "away_team")
            .order_by(F("match_date").desc(nulls_last=True), "kick_off", "external_id")
        )


def _is_goal(event: MatchEvent) -> bool:
    event_type = event.event_type_name.casefold()
    if event_type in {"own goal for", "own goal against"}:
        return True
    if event_type != "shot":
        return False

    shot = (event.raw_data or {}).get("shot") or {}
    outcome = shot.get("outcome") or {}
    outcome_name = outcome.get("name") if isinstance(outcome, dict) else None
    return isinstance(outcome_name, str) and outcome_name.casefold() == "goal"


class MatchDetailView(generics.RetrieveAPIView):
    permission_classes = (permissions.AllowAny,)
    serializer_class = MatchDetailSerializer
    lookup_field = "external_id"
    lookup_url_kwarg = "match_id"
    queryset = Match.objects.select_related(
        "competition", "season", "home_team", "away_team"
    )

    def retrieve(self, request, *args, **kwargs):
        match = self.get_object()
        goal_events = [
            event
            for event in MatchEvent.objects.filter(
                match=match,
                event_type_name__in=("Shot", "Own Goal For", "Own Goal Against"),
            )
            .select_related("team", "player")
            .order_by("minute", "second", "event_index")
            if _is_goal(event)
        ]

        raw_data = match.raw_data or {}
        stadium = raw_data.get("stadium") or {}
        referee = raw_data.get("referee") or {}
        competition_stage = raw_data.get("competition_stage") or {}
        data = self.get_serializer(match).data
        data["metadata"] = {
            "stadium": stadium.get("name") if isinstance(stadium, dict) else None,
            "referee": referee.get("name") if isinstance(referee, dict) else None,
            "competition_stage": (
                competition_stage.get("name")
                if isinstance(competition_stage, dict)
                else None
            ),
        }
        data["goals"] = {
            "home": match.home_score,
            "away": match.away_score,
            "total": (
                match.home_score + match.away_score
                if match.home_score is not None and match.away_score is not None
                else len(goal_events)
            ),
            "events": [
                {
                    "minute": event.minute,
                    "second": event.second,
                    "team": event.team.name if event.team else None,
                    "player": event.player.name if event.player else None,
                    "own_goal": event.event_type_name.casefold()
                    in {"own goal for", "own goal against"},
                }
                for event in goal_events
            ],
        }
        return Response(data)
