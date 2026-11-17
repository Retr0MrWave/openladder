"""
The old pages' addresses, which redirect to the app's pages, so bookmarks and
links keep working. Only redirects belong here: the app's own routes reach its
fallback page through openladder.spa's catch-all.

The redirects are permanent and keep the query (`?next=`). `/stats/` and
`/stats/<id>/` need none: the catch-all serves them, and the app's router drops
the trailing slash. Old JSON endpoints (`/api/mm/...`) are gone, and 404.
"""

from django.urls import path
from django.views.generic import RedirectView


def to(url: str):
    """A permanent redirect to `url`, with the request's query."""
    return RedirectView.as_view(url=url, permanent=True, query_string=True)


urlpatterns = [
    path("home/", to("/")),
    path("matchmaking/", to("/")),
    path("accounts/profile/", to("/")),
    # Signing out is a POST from the app's account menu
    path("logout/", to("/")),
    path("accounts/logout/", to("/")),
    path("accounts/login/", to("/login")),
    path("accounts/register/", to("/register")),
    path("matchmaking/games/", to("/play")),
    path("matchmaking/<int:game_id>/", to("/play/%(game_id)s")),
    path("matchmaking/match/<int:match_id>/", to("/matches/%(match_id)s")),
    path("matchmaking/found_match/", to("/matches/current")),
]
