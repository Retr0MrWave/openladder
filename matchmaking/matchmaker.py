"""
The matchmaker, which groups queueing players into fair matches, and the
rating updates after a match. docs/ratings.md explains the rating model.

A skill is stored as `mu`, the most likely skill, and `sigma`, how uncertain
it is. This module passes them around as `(mu, sigma)` pairs, and only
`rate()` and `fairness()` use the rating library.
"""

import logging
import math
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import combinations, groupby

import schedule
from django.db import transaction
from django.db.models import Q
from openskill.models import PlackettLuce

from matchmaking.models import FormatHandicap, Game, Match, Queue, Rating, Score, Ticket
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA
from matchmaking.validators import validate_match_format

logger = logging.getLogger(__name__)

MAX_WAIT_TIME = timedelta(minutes=1)
KEEP_ALIVE_TIME = timedelta(seconds=30)

# The rating model: Weng-Lin's Plackett-Luce model, from openskill. Set every
# option here, never per call: some options passed to `rate()` change the
# model for good, and others are ignored.
MODEL = PlackettLuce(mu=DEFAULT_MU, sigma=DEFAULT_SIGMA, margin=0.0)

# A new handicap: no advantage either way, and as uncertain as a new player
HANDICAP_MU = 0.0
HANDICAP_SIGMA = DEFAULT_SIGMA

# A skill as (mu, sigma)
type Skill = tuple[float, float]


@dataclass
class Player:
    user: object
    skill: Skill
    queued_at: datetime


def format_key(team_sizes: Sequence[int]) -> list[int]:
    """`FormatHandicap.team_sizes` for a format: its team sizes from the smallest, e.g. [1, 2]."""
    return sorted(team_sizes)


def handicapped_sizes(team_sizes: Sequence[int]) -> list[int]:
    """The team sizes that play with a handicap: those smaller than the largest team."""
    return sorted({size for size in team_sizes if size < max(team_sizes)})


def _model_teams(teams: Sequence[Sequence[Skill]], handicaps: Mapping[int, Skill]) -> list[list]:
    """
    `teams` as the rating library's teams. A team whose size has a handicap
    gets it as an extra, last player. Every team gets its own copy.
    """
    model_teams = []
    for team in teams:
        players = [MODEL.rating(mu, sigma) for mu, sigma in team]
        if len(team) in handicaps:
            players.append(MODEL.rating(*handicaps[len(team)]))
        model_teams.append(players)
    return model_teams


def _combine_copies(handicap: Skill, copies: Sequence[Skill]) -> Skill:
    """
    A handicap's new skill after a match in which it played for several
    teams, from each team's copy of it.

    The model updates each copy as if it were a separate player, from that
    team's part of the result. Like the evidence from separate matches, the
    changes add up: the mu changes are summed, and so are the shares of the
    variance that each copy lost.
    """
    if len(copies) == 1:
        return copies[0]
    mu, sigma = handicap
    # Before rating, the model adds tau to every sigma, so the copies' new
    # sigmas are relative to that
    variance = sigma**2 + MODEL.tau**2
    new_mu = mu + sum(copy_mu - mu for copy_mu, _ in copies)
    kept = 1 - sum(1 - copy_sigma**2 / variance for _, copy_sigma in copies)
    return new_mu, math.sqrt(variance * max(kept, MODEL.kappa))


def rate(
    teams: Sequence[Sequence[Skill]],
    scores: Sequence[int],
    *,
    lower_score_wins: bool = False,
    handicaps: Mapping[int, Skill] | None = None,
) -> tuple[list[list[Skill]], dict[int, Skill]]:
    """
    The new skills after a match between `teams` with these `scores`, one per
    team. A higher score wins, or a lower one if `lower_score_wins`, and equal
    scores are a tie.

    `handicaps` are the format's handicaps by team size (see
    `FormatHandicap`), which play for every team of that size. Returns the
    players' new skills, by team, and the handicaps' new skills, by team size.
    """
    handicaps = dict(handicaps or {})
    rated = MODEL.rate(
        _model_teams(teams, handicaps),
        scores=[-score if lower_score_wins else score for score in scores],
    )
    new_teams = [
        [(player.mu, player.sigma) for player in rated_team[: len(team)]]
        for team, rated_team in zip(teams, rated, strict=True)
    ]
    new_handicaps = {}
    for size, handicap in handicaps.items():
        copies = [
            (rated_team[size].mu, rated_team[size].sigma)
            for team, rated_team in zip(teams, rated, strict=True)
            if len(team) == size
        ]
        new_handicaps[size] = _combine_copies(handicap, copies) if copies else handicap
    return new_teams, new_handicaps


def fairness(
    teams: Sequence[Sequence[Skill]], handicaps: Mapping[int, Skill] | None = None
) -> float:
    """
    How fair a match between `teams` would be, from 0 to 1: the number of
    teams times the weakest team's chance of winning. It is 1 when every team
    is as likely to win, however uncertain the skills are.
    """
    return len(teams) * min(MODEL.predict_win(_model_teams(teams, handicaps or {})))


def required_wait(match_fairness: float) -> timedelta:
    """
    How long every player of a match has to have queued before they settle
    for a match this fair. A perfectly fair match starts at once, and any
    match starts after `MAX_WAIT_TIME`.
    """
    return MAX_WAIT_TIME * (1 - match_fairness) ** 2


def splits[T](players: Sequence[T], team_sizes: Sequence[int]) -> Iterator[list[list[T]]]:
    """
    Every way to split `players` into teams of `team_sizes`, in that order.
    Teams of the same size are interchangeable, so each grouping is produced
    once: of two teams of the same size, the earlier one has the earlier
    first player.
    """

    def assign(remaining: tuple[int, ...], index: int, first: Mapping[int, int]):
        if index == len(team_sizes):
            yield []
            return
        size = team_sizes[index]
        for team in combinations(remaining, size):
            if team[0] <= first.get(size, -1):
                continue
            rest = tuple(player for player in remaining if player not in team)
            for others in assign(rest, index + 1, {**first, size: team[0]}):
                yield [list(team), *others]

    for split in assign(tuple(range(len(players))), 0, {}):
        yield [[players[i] for i in team] for team in split]


def best_split(
    players: Sequence[Player], team_sizes: Sequence[int], handicaps: Mapping[int, Skill]
) -> tuple[list[list[Player]], float]:
    """The fairest split of `players` into teams of `team_sizes`, and its fairness."""
    best, best_fairness = [], -1.0
    for teams in splits(players, team_sizes):
        value = fairness([[player.skill for player in team] for team in teams], handicaps)
        if value > best_fairness:
            best, best_fairness = teams, value
    return best, best_fairness


def find_match(
    players: Sequence[Player],
    team_sizes: Sequence[int],
    handicaps: Mapping[int, Skill],
    now: datetime,
) -> list[list[Player]] | None:
    """
    The fairest match among `players` that all of its players have waited long
    enough for (see `required_wait()`), as teams in the format's order, or
    None.

    Players with similar skills make the fairest matches, so it sorts them by
    mu and tries each run of consecutive players, split into teams in every
    way.
    """
    players = sorted(players, key=lambda player: (player.skill[0], player.queued_at))
    size = sum(team_sizes)
    best, best_fairness = None, -1.0
    for start in range(len(players) - size + 1):
        teams, value = best_split(players[start : start + size], team_sizes, handicaps)
        if value <= best_fairness:
            continue
        # Every other split of these players is less fair, so it needs a
        # longer wait
        if any(now - player.queued_at < required_wait(value) for team in teams for player in team):
            continue
        best, best_fairness = teams, value
    return best


def get_players(tickets: Sequence[Ticket], game: Game) -> list[Player]:
    """The queueing players with their skills in `game`. Load the tickets' users."""
    skills = {
        rating.user_id: (rating.mu, rating.sigma)
        for rating in Rating.objects.filter(game=game, user__in=[t.user_id for t in tickets])
    }
    return [
        Player(
            user=ticket.user,
            skill=skills.get(ticket.user_id, (DEFAULT_MU, DEFAULT_SIGMA)),
            queued_at=ticket.timestamp,
        )
        for ticket in tickets
    ]


def get_handicaps(game: Game, team_sizes: Sequence[int]) -> dict[int, Skill]:
    """The current handicaps of a format, by team size; a new one for each that has none yet."""
    sizes = handicapped_sizes(team_sizes)
    if not sizes:
        return {}
    stored = {
        handicap.team_size: (handicap.mu, handicap.sigma)
        for handicap in FormatHandicap.objects.filter(game=game, team_sizes=format_key(team_sizes))
    }
    return {size: stored.get(size, (HANDICAP_MU, HANDICAP_SIGMA)) for size in sizes}


def lock_handicaps(game: Game, team_sizes: Sequence[int]) -> dict[int, FormatHandicap]:
    """
    Lock a format's handicaps and return them by team size. The first match
    of a format creates them first, as new handicaps.
    """
    sizes = handicapped_sizes(team_sizes)
    if not sizes:
        return {}
    key = format_key(team_sizes)
    # In one order everywhere: matches of a format lock the same rows
    handicaps = (
        FormatHandicap.objects.select_for_update()
        .filter(game=game, team_sizes=key, team_size__in=sizes)
        .order_by("team_size")
    )
    locked = {handicap.team_size: handicap for handicap in handicaps}
    missing = [size for size in sizes if size not in locked]
    if missing:
        # Another match of the format may be creating them at the same time
        FormatHandicap.objects.bulk_create(
            [
                FormatHandicap(
                    game=game, team_sizes=key, team_size=size, mu=HANDICAP_MU, sigma=HANDICAP_SIGMA
                )
                for size in missing
            ],
            ignore_conflicts=True,
        )
        locked = {handicap.team_size: handicap for handicap in handicaps.all()}
    return locked


def team_name(captain) -> str:
    """A new team's name, after its first player: their first name, or else their username."""
    return f"Team of {captain.first_name if captain.first_name.strip() else captain.username}"


def create_scores(match: Match, teams: Sequence[Sequence[Player]]) -> None:
    """Add the players in `teams` to `match`, with a `Score` each and no result yet."""
    Score.objects.bulk_create(
        [
            Score(match=match, user=player.user, team=index, team_name=team_name(team[0].user))
            for index, team in enumerate(teams)
            for player in team
        ]
    )


def delete_tickets(queue: Queue, teams: Sequence[Sequence[Player]]) -> bool:
    """
    Take the players in `teams` out of `queue`: delete each one's ticket if
    it is still the one they were matched from, in `queue` with the same
    joined-at time. Returns whether every ticket was; if not, the caller
    rolls back.
    """
    players = [player for team in teams for player in team]
    matched_tickets = Q()
    for player in players:
        matched_tickets |= Q(user=player.user, timestamp=player.queued_at)
    deleted, _ = Ticket.objects.filter(matched_tickets, queue=queue).delete()
    return deleted == len(players)


def match_queue(queue: Queue) -> Match | None:
    """
    Start the fairest match in `queue` that its players have waited long
    enough for (see `find_match()`), and take them out of the queue. Returns
    the new match, or None.

    It all happens in one transaction that first locks the queue's active
    tickets, as every writer locks tickets before matches. A ticket that is
    locked because its player is joining, switching or leaving waits for the
    next tick. On SQLite, which has no row locks, the transaction holds the
    database's write lock instead.

    Raises `ValidationError` if the queue's format is invalid, which only
    happens if it was saved without validation.
    """
    validate_match_format(queue.match_format)
    team_sizes = queue.match_format
    with transaction.atomic():
        now = datetime.now(UTC)
        tickets = list(
            Ticket.objects.select_for_update(skip_locked=True, of=("self",))
            .filter(queue=queue, upd_timestamp__gte=now - KEEP_ALIVE_TIME)
            .select_related("user")
            .order_by("pk")
        )
        if len(tickets) < sum(team_sizes):
            return None

        teams = find_match(
            get_players(tickets, queue.game),
            team_sizes,
            get_handicaps(queue.game, team_sizes),
            now,
        )
        if teams is None:
            return None

        # The lock keeps the tickets as they were read, but don't rely on it
        # alone: a player must never land in a match they have left. If a
        # ticket changed, the savepoint undoes these writes and only these.
        # Nothing is written before them, so in production that is the same
        # as rolling back the whole transaction; the tests need the savepoint
        # because they make the racing change inside this transaction.
        with transaction.atomic():
            if not delete_tickets(queue, teams):
                logger.info("Queue %s: a matched ticket changed; trying again next tick", queue.pk)
                transaction.set_rollback(True)
                return None
            match = Match.objects.create(queue=queue, timestamp=now)
            create_scores(match, teams)
    return match


def tick() -> list[Match]:
    """
    Start a match in each queue that has one ready (see `match_queue()`).
    The matchmaker runs it every 2 seconds. Returns the new matches.

    A queue that fails, say because its format is invalid, is logged and
    skipped, so that it doesn't keep the queues after it from matching.
    """
    new_matches = []
    for queue in Queue.objects.select_related("game").order_by("pk"):
        try:
            match = match_queue(queue)
        except Exception:
            logger.exception("Matching queue %s failed", queue.pk)
            continue
        if match is not None:
            new_matches.append(match)
    return new_matches


def run_schedule(
    stop: threading.Event,
    interval: float = 1,
    scheduler: schedule.Scheduler = schedule.default_scheduler,
) -> None:
    """
    Run the scheduled jobs that are due every `interval` seconds, until
    `stop` is set. A job that fails, say a tick that can't list the queues
    because the database is locked, is logged and runs again on the next
    pass: one failed tick must not stop matchmaking for everyone.
    """
    while not stop.is_set():
        try:
            scheduler.run_pending()
        except Exception:
            logger.exception("A matchmaker job failed")
        time.sleep(interval)


def run_continuously(interval=1):
    """Continuously run, while executing pending jobs at each
    elapsed time interval.
    @return cease_continuous_run: threading. Event which can
    be set to cease continuous run. Please note that it is
    *intended behavior that run_continuously() does not run
    missed jobs*. For example, if you've registered a job that
    should run every minute and you set a continuous run
    interval of one hour then your job won't be run 60 times
    at each interval but only once.
    """
    cease_continuous_run = threading.Event()
    threading.Thread(
        target=run_schedule, args=(cease_continuous_run, interval), name="matchmaker"
    ).start()
    return cease_continuous_run


def update_ratings(match: Match) -> None:
    """
    Rate a match whose every score is reported: update its players' ratings
    and its format's handicaps, and store each player's change on their
    `Score`. Players without a rating start from a new one.

    Call it once per match, inside the transaction that concludes it, after
    locking the players' ratings. It locks the handicaps itself.
    """
    game = match.queue.game
    scores = list(Score.objects.filter(match=match).order_by("team", "score_id"))
    # A team's score is stored on each of its rows; the first one counts
    teams = [list(rows) for _, rows in groupby(scores, key=lambda score: score.team)]
    if any(team[0].score is None for team in teams):
        raise ValueError(f"Match #{match.pk} has a team without a score")

    ratings = {
        rating.user_id: rating
        for rating in Rating.objects.filter(game=game, user__in=[s.user_id for s in scores])
    }
    new_ratings = [
        Rating(user_id=score.user_id, game=game, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)
        for score in scores
        if score.user_id not in ratings
    ]
    # Sets their primary keys, which saving them below needs
    for rating in Rating.objects.bulk_create(new_ratings):
        ratings[rating.user_id] = rating

    handicaps = lock_handicaps(game, [len(team) for team in teams])

    new_teams, new_handicaps = rate(
        [[(ratings[s.user_id].mu, ratings[s.user_id].sigma) for s in team] for team in teams],
        [team[0].score for team in teams],
        lower_score_wins=game.lower_score_wins,
        handicaps={size: (handicap.mu, handicap.sigma) for size, handicap in handicaps.items()},
    )

    for team, new_skills in zip(teams, new_teams, strict=True):
        for score, (mu, sigma) in zip(team, new_skills, strict=True):
            rating = ratings[score.user_id]
            score.rating_after = mu
            score.rating_delta = mu - rating.mu
            score.sigma_before = rating.sigma
            score.sigma_after = sigma
            rating.mu, rating.sigma = mu, sigma
    Score.objects.bulk_update(
        scores, ["rating_after", "rating_delta", "sigma_before", "sigma_after"]
    )
    Rating.objects.bulk_update(list(ratings.values()), ["mu", "sigma"])

    for size, handicap in handicaps.items():
        handicap.mu, handicap.sigma = new_handicaps[size]
    FormatHandicap.objects.bulk_update(list(handicaps.values()), ["mu", "sigma"])
