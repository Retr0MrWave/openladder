"""
The logged-in user's stats, match history and rating history, and each game's
leaderboard.

Ratings are displayed ratings (`matchmaking.ratings`), each with a
`provisional` flag. Provisional players are listed, but not ranked: a rank
counts only established ratings in the game, and is a competition rank
(1, 2, 2, 4), so tied players share it. A leaderboard lists established
players first, then provisional ones, each from the highest rating down.

Histories are ordered by when each match concluded. A match that hasn't
concluded, or that concluded before that time was stored, counts from when
it was created.
"""

from collections.abc import Iterable
from datetime import datetime

from django.db.models import (
    BooleanField,
    Count,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    QuerySet,
    Subquery,
    Window,
)
from django.db.models.functions import Coalesce, Rank
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, Query, Router, Schema

from matchmaking.api.common import game_ref, match_status, paginate, queue_ref, user_ref
from matchmaking.api.errors import error_responses
from matchmaking.api.schemas import (
    GameRefOut,
    MatchStatus,
    PageMeta,
    PageQuery,
    QueueRefOut,
    UserOut,
)
from matchmaking.models import Game, Rating, Score
from matchmaking.ratings import (
    display_delta,
    display_rating,
    display_rating_after,
    is_provisional,
    ordinal,
    ordinal_expression,
    provisional_q,
)

router = Router(tags=["stats"])


class UserGameStatsOut(Schema):
    game: GameRefOut
    rating: int  # the displayed rating
    provisional: bool
    rank: int | None  # among the established ratings in the game; null while provisional
    players_ranked: int  # established ratings in the game
    matches_played: int  # my concluded matches in the game


class UserStatsOut(Schema):
    matches_played: int  # my concluded matches in every game
    games: list[UserGameStatsOut]  # the games I have a rating in, ordered by id
    highest_rated_game: UserGameStatsOut | None  # null without games
    most_played_game: UserGameStatsOut | None  # null without concluded matches


class MatchHistoryQuery(PageQuery):
    game_id: int | None = None  # only this game's matches


class MatchSummaryOut(Schema):
    id: int
    queue: QueueRefOut
    created_at: datetime
    # Null until the match concludes, and for matches that concluded before
    # this time was stored
    concluded_at: datetime | None
    status: MatchStatus
    my_team_index: int
    needs_my_confirmation: bool  # the result waits for me to confirm or reject it
    rating_after: int | None  # my displayed rating after this match; null until it concludes
    provisional: bool | None  # whether rating_after is provisional; null when it is
    rating_delta: int | None  # how much this match changed my displayed rating; null until then


class MatchHistoryPageOut(PageMeta):
    items: list[MatchSummaryOut]  # newest first


class RatingHistoryQuery(Schema):
    limit: int = Field(50, ge=1, le=500)  # how many of my latest rated matches


class RatingPointOut(Schema):
    match_id: int
    created_at: datetime
    concluded_at: datetime | None  # null for matches concluded before it was stored
    rating: int  # my displayed rating after the match
    provisional: bool
    # How much the match changed my displayed rating. When matches conclude out
    # of order, rating - rating_delta isn't the previous point's rating.
    rating_delta: int


class RatingHistoryOut(Schema):
    points: list[RatingPointOut]  # oldest first, ready to plot


class LeaderboardQuery(PageQuery):
    page_size: int = Field(50, ge=1, le=100)


class LeaderboardEntryOut(Schema):
    rank: int | None  # null while provisional
    user: UserOut
    rating: int  # the displayed rating
    provisional: bool


class LeaderboardPageOut(PageMeta):
    items: list[LeaderboardEntryOut]  # established players first, then provisional ones
    me: LeaderboardEntryOut | None  # my entry, on whichever page; null without a rating


def subquery_count(queryset: QuerySet, constant_field: str) -> Coalesce:
    """
    How many rows `queryset` has, as an annotation for an outer query:
    `queryset` filters on the outer row through `OuterRef`, and
    `constant_field` is a field that this filter makes the same in every row,
    e.g. the game. It runs inside the outer query, so it adds no query of its
    own.
    """
    counts = queryset.order_by().values(constant_field).annotate(count=Count("pk")).values("count")
    return Coalesce(Subquery(counts), 0)


def ratings_with_rank(**filters) -> QuerySet[Rating]:
    """
    The `Rating`s matching `filters`, each annotated with `players_ranked`,
    the number of established ratings in its game, and `players_above`, how
    many of them have a higher ordinal. An established rating's rank is
    `players_above + 1`.

    Use this to rank single ratings. A window function would rank only the
    ratings that the filters leave.
    """
    established = Rating.objects.filter(game=OuterRef("game")).exclude(provisional_q())
    above = established.alias(other_ordinal=ordinal_expression()).filter(
        other_ordinal__gt=OuterRef("own_ordinal")
    )
    return (
        Rating.objects.filter(**filters)
        .alias(own_ordinal=ordinal_expression())
        .annotate(
            players_ranked=subquery_count(established, "game"),
            players_above=subquery_count(above, "game"),
        )
    )


def rank_of(rating: Rating) -> int | None:
    """The rank of a rating from `ratings_with_rank()`, or None while it is provisional."""
    return None if is_provisional(rating.sigma) else rating.players_above + 1


def history_time() -> Coalesce:
    """When a `Score`'s match counts as played: when it concluded, or else when it was created."""
    return Coalesce("match__concluded_at", "match__timestamp")


def user_game_stats_out(rating: Rating) -> dict:
    """A rating from `get_my_stats()`'s query as `UserGameStatsOut`."""
    return {
        "game": game_ref(rating.game),
        "rating": display_rating(rating.mu, rating.sigma),
        "provisional": is_provisional(rating.sigma),
        "rank": rank_of(rating),
        "players_ranked": rating.players_ranked,
        "matches_played": rating.matches_played,
    }


def highest_rated(ratings: Iterable[Rating]) -> Rating | None:
    """The highest rating by ordinal; on a tie, the game with the lower id."""
    return max(
        ratings,
        key=lambda rating: (ordinal(rating.mu, rating.sigma), -rating.game_id),
        default=None,
    )


def most_played(ratings: Iterable[Rating]) -> Rating | None:
    """
    The rating with the most matches played, if any; on a tie, the higher
    rating, then the game with the lower id.
    """
    return max(
        (rating for rating in ratings if rating.matches_played > 0),
        key=lambda rating: (
            rating.matches_played,
            ordinal(rating.mu, rating.sigma),
            -rating.game_id,
        ),
        default=None,
    )


def match_summary_out(score: Score) -> dict:
    """One of my `Score`s from `list_my_matches()`'s query as `MatchSummaryOut`."""
    match = score.match
    status = match_status(match.has_concluded, not score.scores_missing)
    rating_after = display_rating_after(
        rating_after=score.rating_after, sigma_after=score.sigma_after
    )
    return {
        "id": match.pk,
        "queue": queue_ref(match.queue),
        "created_at": match.timestamp,
        "concluded_at": match.concluded_at,
        "status": status,
        "my_team_index": score.team,
        "needs_my_confirmation": (
            status == MatchStatus.awaiting_confirmation and not score.score_confirmed
        ),
        "rating_after": rating_after,
        "provisional": None if rating_after is None else is_provisional(score.sigma_after),
        "rating_delta": display_delta(
            rating_after=score.rating_after,
            rating_delta=score.rating_delta,
            sigma_before=score.sigma_before,
            sigma_after=score.sigma_after,
        ),
    }


def rating_point_out(score: Score) -> dict:
    """One of my `Score`s from `get_my_rating_history()`'s query as `RatingPointOut`."""
    return {
        "match_id": score.match_id,
        "created_at": score.match.timestamp,
        "concluded_at": score.match.concluded_at,
        "rating": display_rating(score.rating_after, score.sigma_after),
        "provisional": is_provisional(score.sigma_after),
        "rating_delta": display_delta(
            rating_after=score.rating_after,
            rating_delta=score.rating_delta,
            sigma_before=score.sigma_before,
            sigma_after=score.sigma_after,
        ),
    }


def leaderboard_entry_out(rating: Rating, user, rank: int | None) -> dict:
    return {
        "rank": rank,
        "user": user_ref(user),
        "rating": display_rating(rating.mu, rating.sigma),
        "provisional": is_provisional(rating.sigma),
    }


@router.get("/me/stats", response={200: UserStatsOut, **error_responses(401)})
def get_my_stats(request: HttpRequest):
    """
    My rating, rank and number of matches played in each game I have a
    rating in, and in which game I'm rated highest and play most.
    """
    my_matches = Score.objects.filter(user=request.user, match__has_concluded=True)
    ratings = list(
        ratings_with_rank(user=request.user)
        .annotate(
            matches_played=subquery_count(
                my_matches.filter(match__queue__game=OuterRef("game")), "user"
            )
        )
        .select_related("game")
        .order_by("game_id")
    )
    games = {rating.game_id: user_game_stats_out(rating) for rating in ratings}
    highest, most = highest_rated(ratings), most_played(ratings)
    return {
        "matches_played": my_matches.count(),
        "games": list(games.values()),
        "highest_rated_game": games[highest.game_id] if highest else None,
        "most_played_game": games[most.game_id] if most else None,
    }


@router.get("/me/matches", response={200: MatchHistoryPageOut, **error_responses(401, 422)})
def list_my_matches(request: HttpRequest, query: Query[MatchHistoryQuery]):
    """
    The matches I played in, in every state, newest first: by when they
    concluded, or else were created. `game_id` filters them by game; an
    unknown game has none.
    """
    scores = (
        Score.objects.filter(user=request.user)
        .select_related("match__queue__game")
        .annotate(scores_missing=Exists(Score.objects.filter(match=OuterRef("match"), score=None)))
        .order_by(history_time().desc(), "-match_id")
    )
    if query.game_id is not None:
        # By the game's pk: Django answers an id too large for the database
        # with no rows only for a lookup on the id field itself
        scores = scores.filter(match__queue__game__pk=query.game_id)
    page = paginate(scores, query)
    return {**page, "items": [match_summary_out(score) for score in page["items"]]}


@router.get(
    "/me/games/{game_id}/rating-history",
    response={200: RatingHistoryOut, **error_responses(401, 404, 422)},
)
def get_my_rating_history(request: HttpRequest, game_id: int, query: Query[RatingHistoryQuery]):
    """
    My rating after each of my latest `limit` concluded matches in the game,
    oldest first. Plot the points as they are: when matches conclude out of
    order, a point's `rating - rating_delta` isn't the previous point's rating.
    """
    game = get_object_or_404(Game, pk=game_id)
    scores = (
        Score.objects.filter(
            user=request.user,
            match__queue__game=game,
            match__has_concluded=True,
            # Matches rated before sigmas were stored have no displayed rating
            rating_after__isnull=False,
            rating_delta__isnull=False,
            sigma_before__isnull=False,
            sigma_after__isnull=False,
        )
        .select_related("match")
        .order_by(history_time().desc(), "-match_id")
    )
    latest = list(scores[: query.limit])
    return {"points": [rating_point_out(score) for score in reversed(latest)]}


@router.get(
    "/games/{game_id}/leaderboard",
    response={200: LeaderboardPageOut, **error_responses(401, 404, 422)},
)
def get_leaderboard(request: HttpRequest, game_id: int, query: Query[LeaderboardQuery]):
    """
    Everyone with a rating in the game: established players first, then
    provisional ones, each from the highest rating down. `me` is my own
    entry, on whichever page it is.
    """
    game = get_object_or_404(Game, pk=game_id)
    ratings = (
        Rating.objects.filter(game=game)
        .select_related("user")
        .alias(
            leaderboard_ordinal=ordinal_expression(),
            leaderboard_provisional=ExpressionWrapper(provisional_q(), output_field=BooleanField()),
        )
        # Ranked before the page is sliced, so ties share a rank across pages
        .annotate(
            leaderboard_rank=Window(
                Rank(),
                partition_by=F("leaderboard_provisional"),
                order_by=F("leaderboard_ordinal").desc(),
            )
        )
        .order_by(
            "leaderboard_provisional",
            F("leaderboard_ordinal").desc(),
            "user__username",
            "rating_id",
        )
    )
    page = paginate(ratings, query)
    items = [
        leaderboard_entry_out(
            rating, rating.user, None if is_provisional(rating.sigma) else rating.leaderboard_rank
        )
        for rating in page["items"]
    ]
    mine = ratings_with_rank(game=game, user=request.user).first()
    me = leaderboard_entry_out(mine, request.user, rank_of(mine)) if mine else None
    return {**page, "items": items, "me": me}
