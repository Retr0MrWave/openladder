"""
The old pages' addresses, which redirect to the app's pages, so bookmarks and
links keep working. Only redirects belong here: the app's own routes reach its
fallback page through openladder.spa's catch-all.

The redirects are permanent and keep the query. The old pages sent people to
`/accounts/login/?next=<an old page>`, so a `next` that is one of the
addresses below becomes the app's page for it too, and signing in leads there
instead of to the app's "Not found". `/stats/` and `/stats/<id>/` need no
redirect: the catch-all serves them, and the app's router drops the trailing
slash. Old JSON endpoints (`/api/mm/...`) are gone, and 404.
"""

from urllib.parse import urlsplit, urlunsplit

from django.urls import Resolver404, path, resolve
from django.views.generic import RedirectView


def moved_to(address: str) -> str | None:
    """The app's page for `address` when it is an old page's (a path below), otherwise None."""
    parts = urlsplit(address)
    if parts.scheme or parts.netloc:
        return None
    try:
        match = resolve(parts.path, urlconf=__name__)
    except Resolver404:
        return None
    url = match.func.view_initkwargs["url"] % match.kwargs
    return urlunsplit(("", "", url, parts.query, parts.fragment))


class Redirect(RedirectView):
    """A permanent redirect that keeps the query, with an old page's `next` moved too."""

    permanent = True
    query_string = True

    def get_redirect_url(self, *args, **kwargs):
        query = self.request.GET.copy()
        moved = moved_to(query.get("next", ""))
        if moved is None:
            return super().get_redirect_url(*args, **kwargs)
        query["next"] = moved
        return f"{self.url % kwargs}?{query.urlencode(safe='/')}"


def to(url: str):
    """A redirect to `url`."""
    return Redirect.as_view(url=url)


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
