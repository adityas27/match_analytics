from django.urls import path

from .views import MatchDetailView, SeasonDetailView, SeasonListView, SeasonMatchesView

urlpatterns = [
    path("seasons/", SeasonListView.as_view(), name="season-list"),
    path("seasons/<int:season_id>/", SeasonDetailView.as_view(), name="season-detail"),
    path(
        "seasons/<int:season_id>/matches/",
        SeasonMatchesView.as_view(),
        name="season-matches",
    ),
    path("matches/<int:match_id>/", MatchDetailView.as_view(), name="match-detail"),
]
