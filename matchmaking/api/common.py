"""Helpers shared by the API modules."""

import math

from django.db.models import QuerySet

from matchmaking.api.schemas import MatchStatus, PageQuery
from matchmaking.matchmaker import split_format
from matchmaking.models import Game, Match, Queue


def team_sizes(match_format: str) -> list[int]:
    """A queue's team sizes, e.g. `[2, 2]` for the match format `"2,2"`."""
    return split_format(match_format)[1]


def user_ref(user) -> dict:
    """A user as `UserOut`."""
    return {"id": user.pk, "username": user.username}


def game_ref(game: Game) -> dict:
    """A game as `GameRefOut`."""
    return {"id": game.pk, "name": game.game_name}


def queue_ref(queue: Queue) -> dict:
    """A queue as `QueueRefOut`. Load the game with `select_related` to avoid a query."""
    return {"id": queue.pk, "name": queue.queue_name, "game": game_ref(queue.game)}


def match_status(has_concluded: bool, all_scores_reported: bool) -> MatchStatus:
    if has_concluded:
        return MatchStatus.concluded
    if all_scores_reported:
        return MatchStatus.awaiting_confirmation
    return MatchStatus.awaiting_scores


def current_match(user) -> Match | None:
    """The user's newest unconcluded match, with its queue and game."""
    return (
        Match.objects.filter(score__user=user, has_concluded=False)
        .select_related("queue__game")
        .order_by("-timestamp", "-match_id")
        .first()
    )


def paginate(queryset: QuerySet, query: PageQuery) -> dict:
    """
    One page of `queryset`: a dict with `items` (a list) and the `PageMeta`
    fields. Order the queryset by fields that end in a unique one, so pages
    are stable.

    A page past the end has no items. It is answered from the count alone,
    so the database never gets an offset beyond its rows, which can overflow
    for a huge `page`.
    """
    count = queryset.count()
    offset = (query.page - 1) * query.page_size
    items = list(queryset[offset : offset + query.page_size]) if offset < count else []
    return {
        "items": items,
        "count": count,
        "page": query.page,
        "page_size": query.page_size,
        "num_pages": max(1, math.ceil(count / query.page_size)),
    }
