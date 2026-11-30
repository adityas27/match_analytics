from rest_framework import serializers

from .models import Competition, Match, Season, Team


class CompetitionSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Competition
        fields = ("external_id", "name", "country_name")


class SeasonSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Season
        fields = ("external_id", "name")


class TeamSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Team
        fields = ("external_id", "name", "country_name")


class SeasonSerializer(serializers.ModelSerializer):
    match_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Season
        fields = ("external_id", "name", "match_count")


class MatchSummarySerializer(serializers.ModelSerializer):
    competition = CompetitionSummarySerializer(read_only=True)
    season = SeasonSummarySerializer(read_only=True)
    home_team = TeamSummarySerializer(read_only=True)
    away_team = TeamSummarySerializer(read_only=True)

    class Meta:
        model = Match
        fields = (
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
            "match_week",
        )


class MatchDetailSerializer(MatchSummarySerializer):
    class Meta(MatchSummarySerializer.Meta):
        fields = MatchSummarySerializer.Meta.fields + ("match_status_360",)
