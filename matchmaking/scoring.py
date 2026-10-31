"""
The rules for a match's result: reporting, confirming and rejecting scores,
renaming teams, and concluding the match, which updates its players' ratings.

The JSON API (`matchmaking.api.matches`) and the old match endpoints share
these rules, and every change to a match's `Score` rows goes through this
module. Make each change inside `transaction.atomic()`, on the rows that
`get_match_for_participant(..., for_update=True)` returns: it locks the match
first, so the changes to one match happen one at a time.

A match's result goes through three states (`MatchStatus`):

- `awaiting_scores`: a player reports every team's score at once. Reporting
  counts as confirming.
- `awaiting_confirmation`: every other player, teammates included, confirms
  the result, or one of them rejects it, which clears it.
- `concluded`: every player has confirmed and the ratings have been updated.
  The match never changes again.

A team's score is stored on each of its players' rows. Writers set them all
together, and the first row in `score_id` order counts.

A change that the match's state doesn't allow raises `MatchStateError`, and a
result that doesn't list each team exactly once raises `TeamMismatch`. Both
are raised before anything is written.
"""

from collections.abc import Sequence
from itertools import groupby

from django.http import Http404
from django.utils import timezone

from matchmaking import matchmaker
from matchmaking.api.common import match_status
from matchmaking.api.errors import ErrorCode
from matchmaking.api.schemas import MatchStatus
from matchmaking.models import Match, Rating, Score
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

# A result as (team index, score) pairs, e.g. [(0, 11), (1, 7)]
type Result = Sequence[tuple[int, int]]


class MatchStateError(Exception):
    """A change that the match's current state doesn't allow (a 409 in the API)."""

    def __init__(self, code: ErrorCode, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


class TeamMismatch(Exception):
    """A result that doesn't list each team of the match exactly once."""


def load_scores(match: Match) -> list[Score]:
    """The match's `Score` rows with their users, by team, then `score_id` (captain first)."""
    return list(match.score_set.select_related("user").order_by("team", "score_id"))


def own_score(scores: Sequence[Score], user) -> Score:
    """`user`'s row among `scores`. Raises `Http404` if they aren't a player."""
    for score in scores:
        if score.user_id == user.pk:
            return score
    raise Http404


def get_match_for_participant(
    user, match_id: int, *, for_update: bool = False
) -> tuple[Match, list[Score], Score]:
    """
    The match with its queue and game, its `Score` rows from `load_scores()`,
    and `user`'s own row. Raises `Http404` both when the match doesn't exist
    and when `user` isn't one of its players, so the two can't be told apart.

    `for_update` also locks the match until the end of the transaction, so
    use it inside `transaction.atomic()`. The rows are read after the lock.
    """
    # Filter by the match's own key: unlike `Score.match_id`, it handles ids
    # too large for the database
    matches = Match.objects.filter(pk=match_id)
    if for_update:
        # Check membership first, so other users can't lock the match. A
        # player's row is never deleted.
        if not matches.filter(score__user=user).exists():
            raise Http404
        matches = matches.select_for_update(of=("self",))
    else:
        matches = matches.filter(score__user=user)
    match = matches.select_related("queue__game").first()
    if match is None:
        raise Http404
    scores = load_scores(match)
    return match, scores, own_score(scores, user)


def teams(scores: Sequence[Score]) -> list[list[Score]]:
    """The rows from `load_scores()` grouped by team, in team order."""
    return [list(rows) for _, rows in groupby(scores, key=lambda score: score.team)]


def team_scores(scores: Sequence[Score]) -> dict[int, int | None]:
    """Each team's score by team index, None until reported."""
    return {team[0].team: team[0].score for team in teams(scores)}


def get_status(match: Match, scores: Sequence[Score]) -> MatchStatus:
    return match_status(match.has_concluded, all(score.score is not None for score in scores))


def needs_confirmation(match: Match, scores: Sequence[Score], mine: Score) -> bool:
    """Whether the reported result waits for `mine`'s player to confirm it."""
    return (
        get_status(match, scores) == MatchStatus.awaiting_confirmation and not mine.score_confirmed
    )


def check_teams(scores: Sequence[Score], result: Result) -> None:
    """Raise `TeamMismatch` unless `result` lists each team of the match exactly once."""
    indexes = [index for index, _ in result]
    if len(set(indexes)) != len(indexes) or set(indexes) != {score.team for score in scores}:
        raise TeamMismatch("List the score of each team in the match exactly once.")


def result_equals(scores: Sequence[Score], result: Result) -> bool:
    """Whether `result` is the stored result: the same teams, each with the same score."""
    reported = dict(result)
    return len(reported) == len(result) and reported == team_scores(scores)


def match_concluded() -> MatchStateError:
    return MatchStateError(ErrorCode.match_concluded, "The match has concluded.")


def scores_not_reported() -> MatchStateError:
    return MatchStateError(ErrorCode.scores_not_reported, "The scores haven't been reported yet.")


def scores_changed() -> MatchStateError:
    return MatchStateError(
        ErrorCode.scores_changed, "The scores have changed since you loaded the match."
    )


def rename_team(match: Match, scores: Sequence[Score], mine: Score, name: str) -> None:
    """Rename the team of `mine`'s player, until the match concludes."""
    if match.has_concluded:
        raise match_concluded()
    team = [score for score in scores if score.team == mine.team]
    for score in team:
        score.team_name = name
    Score.objects.bulk_update(team, ["team_name"])


def report_scores(match: Match, scores: Sequence[Score], mine: Score, result: Result) -> None:
    """
    Record every team's score, reported by `mine`'s player, which counts as
    their confirmation. Everyone else has to confirm it, even if they
    confirmed an earlier result. A partial report from the old endpoint is
    overwritten.
    """
    status = get_status(match, scores)
    if status == MatchStatus.concluded:
        raise match_concluded()
    if status == MatchStatus.awaiting_confirmation:
        raise MatchStateError(
            ErrorCode.scores_already_reported,
            "The scores have already been reported. Reject them to report different ones.",
        )
    check_teams(scores, result)

    reported = dict(result)
    for score in scores:
        score.score = reported[score.team]
        score.score_confirmed = score.pk == mine.pk
    Score.objects.bulk_update(scores, ["score", "score_confirmed"])
    conclude_if_confirmed(match, scores)


def report_team_score(
    match: Match, scores: Sequence[Score], mine: Score, team: int, value: int
) -> None:
    """
    Record one team's score, the way the old match room reports a result: one
    request per team. Like a full report, it counts as the confirmation of
    `mine`'s player, and everyone else has to confirm again. Two players who
    report at the same time can mix a result, but someone is then asked to
    confirm it, and can reject it.

    Raises `TeamMismatch` if the match has no such team.
    """
    if match.has_concluded:
        raise match_concluded()
    team_rows = [score for score in scores if score.team == team]
    if not team_rows:
        raise TeamMismatch(f"The match has no team {team}.")
    if any(score.score is not None for score in team_rows):
        raise MatchStateError(
            ErrorCode.scores_already_reported, "This team's score has already been reported."
        )

    for score in scores:
        if score.team == team:
            score.score = value
        score.score_confirmed = score.pk == mine.pk
    Score.objects.bulk_update(scores, ["score", "score_confirmed"])
    conclude_if_confirmed(match, scores)


def confirm_scores(
    match: Match, scores: Sequence[Score], mine: Score, result: Result | None
) -> None:
    """
    Confirm the reported result as `mine`'s player, and conclude the match
    once every player has confirmed it.

    `result` is the result the player saw, which must still be the stored
    one. Confirming a concluded match's final result again changes nothing,
    so retries succeed. The old endpoint doesn't send a result: with None,
    whatever is stored is confirmed.
    """
    status = get_status(match, scores)
    if status == MatchStatus.concluded:
        if result is None or result_equals(scores, result):
            return
        raise match_concluded()
    if status == MatchStatus.awaiting_scores:
        raise scores_not_reported()
    if result is not None:
        check_teams(scores, result)
        if not result_equals(scores, result):
            raise scores_changed()

    if not mine.score_confirmed:
        mine.score_confirmed = True
        mine.save(update_fields=["score_confirmed"])
    conclude_if_confirmed(match, scores)


def reject_scores(match: Match, scores: Sequence[Score], result: Result | None) -> None:
    """
    Clear the reported result and every confirmation, so that a result can be
    reported again. Any player can reject it, until the match concludes.

    `result` is the result the player saw, which must still be the stored
    one. The old endpoint doesn't send a result: with None, whatever is
    stored is cleared, even a partial report.
    """
    if match.has_concluded:
        raise match_concluded()
    if result is not None:
        if get_status(match, scores) == MatchStatus.awaiting_scores:
            raise scores_not_reported()
        check_teams(scores, result)
        if not result_equals(scores, result):
            raise scores_changed()

    for score in scores:
        score.score = None
        score.score_confirmed = False
    Score.objects.bulk_update(scores, ["score", "score_confirmed"])


def conclude_if_confirmed(match: Match, scores: Sequence[Score]) -> None:
    """
    Conclude the match if every score is reported and every player has
    confirmed: mark it concluded and update its players' ratings, at most
    once. An error rolls back the whole transaction, so the match stays
    unconcluded.
    """
    if get_status(match, scores) != MatchStatus.awaiting_confirmation:
        return
    if not all(score.score_confirmed for score in scores):
        return

    now = timezone.now()
    # Compare and set: on a database without row locks, another request may
    # have concluded the match since it was read
    if not Match.objects.filter(pk=match.pk, has_concluded=False).update(
        has_concluded=True, concluded_at=now
    ):
        return
    game = match.queue.game
    for score in scores:
        Rating.objects.get_or_create(
            user=score.user, game=game, defaults={"mu": DEFAULT_MU, "sigma": DEFAULT_SIGMA}
        )
    # Lock the players' ratings in one order everywhere: a player can be in
    # two unconcluded matches of the same game
    list(
        Rating.objects.select_for_update()
        .filter(game=game, user__in=[score.user_id for score in scores])
        .order_by("rating_id")
    )
    matchmaker.update_ratings(match)
    match.has_concluded, match.concluded_at = True, now
