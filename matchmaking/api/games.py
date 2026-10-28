"""
Games and their queues, with the logged-in user's rating in each game.

`icon` is a key that the SPA maps to its own bundled image, not a URL.
"""

from django.db.models import OuterRef, Prefetch, QuerySet, Subquery
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from matchmaking.api.common import team_sizes
from matchmaking.api.errors import error_responses
from matchmaking.models import Game, Queue, Rating
from matchmaking.ratings import display_rating, is_provisional

router = Router(tags=["games"])

# Icon keys by game id, and by (game id, queue id), as the old pages looked
# them up. Games and queues will store their own keys (#22).
GAME_ICONS = {1: "ping_pong"}
QUEUE_ICONS = {(1, 1): "person", (1, 2): "group"}


class QueueOut(Schema):
    id: int
    name: str
    icon: str | None
    team_sizes: list[int]  # e.g. [2, 2] for two teams of two


class GameOut(Schema):
    id: int
    name: str
    icon: str | None
    my_rating: int | None  # the displayed rating; null if I have never queued for the game
    my_rating_provisional: bool | None  # null when my_rating is
    queues: list[QueueOut]  # ordered by id


def games_with_my_rating(user) -> QuerySet[Game]:
    """Games ordered by id, with `user`'s `my_mu` and `my_sigma` (None without a rating) and their queues."""
    my_rating = Rating.objects.filter(user=user, game=OuterRef("pk"))
    return (
        Game.objects.annotate(
            my_mu=Subquery(my_rating.values("mu")),
            my_sigma=Subquery(my_rating.values("sigma")),
        )
        .prefetch_related(Prefetch("queue_set", queryset=Queue.objects.order_by("queue_id")))
        .order_by("game_id")
    )


def queue_out(queue: Queue) -> dict:
    return {
        "id": queue.pk,
        "name": queue.queue_name,
        "icon": QUEUE_ICONS.get((queue.game_id, queue.pk)),
        "team_sizes": team_sizes(queue.match_format),
    }


def game_out(game: Game) -> dict:
    """A game from `games_with_my_rating()` as `GameOut`."""
    has_rating = game.my_mu is not None
    return {
        "id": game.pk,
        "name": game.game_name,
        "icon": GAME_ICONS.get(game.pk),
        "my_rating": display_rating(game.my_mu, game.my_sigma) if has_rating else None,
        "my_rating_provisional": is_provisional(game.my_sigma) if has_rating else None,
        "queues": [queue_out(queue) for queue in game.queue_set.all()],
    }


@router.get("/games", response={200: list[GameOut], **error_responses(401)})
def list_games(request: HttpRequest):
    """Every game with its queues, and my rating in each."""
    return [game_out(game) for game in games_with_my_rating(request.user)]


@router.get("/games/{game_id}", response={200: GameOut, **error_responses(401, 404, 422)})
def get_game(request: HttpRequest, game_id: int):
    """One game with its queues, and my rating in it."""
    return game_out(get_object_or_404(games_with_my_rating(request.user), pk=game_id))
