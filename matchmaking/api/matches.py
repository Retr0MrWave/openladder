"""
The match room: a match's teams, players and result, as one of its players
sees it.

Only a match's players can see or change it. For anyone else it doesn't
exist: they get the same 404 as for an unknown id.

A result is reported for every team at once. Every other player then
confirms it, or rejects it to clear it, and the match concludes when every
player has confirmed. Confirm and reject send the result the player saw, so
they never act on a result that changed in the meantime (409
`scores_changed`). A concluded match never changes: confirming its final
result again just returns it, so a retry succeeds.

Team names are plain text. Clients must show them as text, never as HTML.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated

from django.db import transaction
from django.http import HttpRequest
from ninja import Field, Router, Schema
from ninja.errors import ValidationError
from pydantic import StringConstraints

from matchmaking import scoring
from matchmaking.api.common import current_match, queue_ref, user_ref
from matchmaking.api.errors import ApiError, ErrorCode, error_responses, field_error
from matchmaking.api.schemas import MatchStatus, QueueRefOut, UserOut
from matchmaking.models import Match, Score
from matchmaking.ratings import display_delta, display_rating_after, is_provisional

# `scoring` imports the `matchmaking.api` package, which imports this module,
# so `scoring` may still be loading here: use it only inside functions

router = Router(tags=["matches"])


class TeamNameIn(Schema):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class TeamScoreIn(Schema):
    team_index: int = Field(ge=0)
    score: int = Field(ge=0, le=2_147_483_647)  # fits an IntegerField on every database


class ScoresIn(Schema):
    # Reporting: the result to record. Confirming or rejecting: the result the
    # player saw, to act on only if it's still the stored one.
    scores: list[TeamScoreIn] = Field(min_length=1)  # each team exactly once


class PlayerOut(Schema):
    user: UserOut
    score_confirmed: bool
    rating_after: int | None  # the displayed rating after this match; null until it concludes
    provisional: bool | None  # whether rating_after is provisional; null when it is
    rating_delta: int | None  # how much this match changed the displayed rating; null until then


class TeamOut(Schema):
    index: int  # 0-based
    name: str
    score: int | None  # null until reported
    players: list[PlayerOut]  # the captain first


class MatchOut(Schema):
    id: int
    queue: QueueRefOut
    created_at: datetime
    status: MatchStatus
    my_team_index: int
    needs_my_confirmation: bool  # the result waits for me to confirm or reject it
    teams: list[TeamOut]  # ordered by index


def player_out(score: Score) -> dict:
    rating_after = display_rating_after(
        rating_after=score.rating_after, sigma_after=score.sigma_after
    )
    return {
        "user": user_ref(score.user),
        "score_confirmed": score.score_confirmed,
        "rating_after": rating_after,
        "provisional": None if rating_after is None else is_provisional(score.sigma_after),
        "rating_delta": display_delta(
            rating_after=score.rating_after,
            rating_delta=score.rating_delta,
            sigma_before=score.sigma_before,
            sigma_after=score.sigma_after,
        ),
    }


def team_out(team: list[Score]) -> dict:
    """A team's rows, captain first, as `TeamOut`."""
    captain = team[0]
    name = captain.team_name
    return {
        "index": captain.team,
        "name": name if name and name.strip() else f"Team {captain.team + 1}",
        "score": captain.score,
        "players": [player_out(score) for score in team],
    }


def match_out(match: Match, scores: list[Score], mine: Score) -> dict:
    """A match from `scoring.get_match_for_participant()` as `MatchOut`."""
    return {
        "id": match.pk,
        "queue": queue_ref(match.queue),
        "created_at": match.timestamp,
        "status": scoring.get_status(match, scores),
        "my_team_index": mine.team,
        "needs_my_confirmation": scoring.needs_confirmation(match, scores, mine),
        "teams": [team_out(team) for team in scoring.teams(scores)],
    }


def result(payload: ScoresIn) -> list[tuple[int, int]]:
    """The scores in a request as `scoring` takes them."""
    return [(team.team_index, team.score) for team in payload.scores]


@contextmanager
def scoring_errors() -> Iterator[None]:
    """Answer the errors that `scoring` raises with their API responses."""
    try:
        yield
    except scoring.MatchStateError as error:
        raise ApiError(409, error.code, error.detail) from error
    except scoring.TeamMismatch as error:
        raise ValidationError(
            [field_error(["body", "payload", "scores"], str(error), "team_mismatch")]
        ) from error


@contextmanager
def locked_match(request: HttpRequest, match_id: int) -> Iterator[tuple]:
    """
    My match, locked for a change until the block ends: the match, its rows
    and my row. Errors from `scoring` become error responses, and nothing is
    written.
    """
    with transaction.atomic(), scoring_errors():
        yield scoring.get_match_for_participant(request.user, match_id, for_update=True)


def changed_match(request: HttpRequest, match_id: int) -> dict:
    """My match as `MatchOut`, read again after a change."""
    return match_out(*scoring.get_match_for_participant(request.user, match_id))


# Registered before /matches/{match_id}, which would otherwise match it
@router.get("/matches/current", response={200: MatchOut, **error_responses(401, 404)})
def get_current_match(request: HttpRequest):
    """
    My newest unconcluded match. Fails with 404 `no_current_match` when I
    have none.
    """
    match = current_match(request.user)
    if match is None:
        raise ApiError(404, ErrorCode.no_current_match, "You have no unconcluded match.")
    scores = scoring.load_scores(match)
    return match_out(match, scores, scoring.own_score(scores, request.user))


@router.get("/matches/{match_id}", response={200: MatchOut, **error_responses(401, 404, 422)})
def get_match(request: HttpRequest, match_id: int):
    """One of my matches, in any state. Poll it every few seconds until it concludes."""
    return match_out(*scoring.get_match_for_participant(request.user, match_id))


@router.put(
    "/matches/{match_id}/team-name",
    response={200: MatchOut, **error_responses(401, 403, 404, 409, 422)},
)
def rename_my_team(request: HttpRequest, match_id: int, payload: TeamNameIn):
    """
    Rename my team, for all of its players. Leading and trailing spaces are
    removed. Fails with 409 `match_concluded` once the match has concluded.
    """
    with locked_match(request, match_id) as (match, scores, mine):
        scoring.rename_team(match, scores, mine, payload.name)
        return changed_match(request, match_id)


@router.post(
    "/matches/{match_id}/scores",
    response={200: MatchOut, **error_responses(401, 403, 404, 409, 422)},
)
def report_scores(request: HttpRequest, match_id: int, payload: ScoresIn):
    """
    Report the result: every team's score, in one request. Reporting counts
    as my confirmation; every other player has to confirm the result too.

    Fails with 409 `scores_already_reported` while a result waits for
    confirmation (refetch the match: to change the result, reject it first),
    and with 422 `team_mismatch` unless the scores list each team exactly
    once.
    """
    with locked_match(request, match_id) as (match, scores, mine):
        scoring.report_scores(match, scores, mine, result(payload))
        return changed_match(request, match_id)


@router.post(
    "/matches/{match_id}/scores/confirm",
    response={200: MatchOut, **error_responses(401, 403, 404, 409, 422)},
)
def confirm_scores(request: HttpRequest, match_id: int, payload: ScoresIn):
    """
    Confirm the reported result. Send the result as I saw it: if it has
    changed since, this fails with 409 `scores_changed` and changes nothing,
    so refetch the match and ask me again.

    The match concludes, and the ratings are updated, when the last player
    confirms. Confirming a concluded match's final result again changes
    nothing; a different result fails with 409 `match_concluded`.
    """
    with locked_match(request, match_id) as (match, scores, mine):
        scoring.confirm_scores(match, scores, mine, result(payload))
        return changed_match(request, match_id)


@router.post(
    "/matches/{match_id}/scores/reject",
    response={200: MatchOut, **error_responses(401, 403, 404, 409, 422)},
)
def reject_scores(request: HttpRequest, match_id: int, payload: ScoresIn):
    """
    Reject the reported result: clear the scores and every confirmation, so
    a result can be reported again. Send the result as I saw it: if it has
    changed since, this fails with 409 `scores_changed` and changes nothing.
    """
    with locked_match(request, match_id) as (match, scores, _):
        scoring.reject_scores(match, scores, result(payload))
        return changed_match(request, match_id)
