"""
Helpers for the API tests: users, queues, matches in any state, and clients
that enforce CSRF checks like a browser session does.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from functools import cache

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import Client
from django.utils import timezone

from matchmaking.models import Game, Match, Queue, Rating, Score
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

User = get_user_model()

# A valid CSRF secret; csrf_client() starts with it in the `csrftoken` cookie
CSRF_TOKEN = "a" * 32


@cache
def _hashed_password(password: str) -> str:
    # Hashing takes about 0.1 s, so hash each password once per test run
    return make_password(password)


def make_user(username: str, password: str = "Test-password-1") -> User:
    """A user who can log in with `password`."""
    return User.objects.create(username=username, password=_hashed_password(password))


def make_queue(
    game_name: str = "Tennis", queue_name: str = "Singles", match_format: list[int] | None = None
) -> Queue:
    """A queue, in a game that is created if needed. The match format defaults to 1v1."""
    game, _ = Game.objects.get_or_create(game_name=game_name)
    if match_format is None:
        match_format = [1, 1]
    return Queue.objects.create(game=game, queue_name=queue_name, match_format=match_format)


def make_match(
    queue: Queue,
    teams: Sequence[Sequence[User]],
    *,
    scores: Sequence[int | None] | None = None,
    confirmed: Collection[User] = (),
    concluded: bool = False,
    rating_changes: Mapping[User, tuple[float, float]] | None = None,
    created_at: datetime | None = None,
    concluded_at: datetime | None = None,
) -> Match:
    """
    A match in `queue` between `teams`, each a list of users, like the
    matchmaker creates it. Players without a rating in the game get the
    default one.

    - `scores`: each team's score, in team order (default: none reported).
    - `confirmed`: the players who have confirmed the scores.
    - `concluded`: whether the match has concluded. `concluded_at` defaults to
      `created_at`, which defaults to now.
    - `rating_changes`: for a concluded match, each player's new `(mu, sigma)`.
      They are stored on the player's `Score` the way `update_ratings` stores
      them, and become the player's `Rating`. Players not listed get no
      rating change values.
    """
    if scores is not None and len(scores) != len(teams):
        raise ValueError("Give one score per team")
    if not concluded and (rating_changes or concluded_at):
        raise ValueError("Only a concluded match has rating changes and a conclusion time")

    created_at = created_at or timezone.now()
    match = Match.objects.create(
        queue=queue,
        timestamp=created_at,
        has_concluded=concluded,
        concluded_at=(concluded_at or created_at) if concluded else None,
    )

    for team_index, team in enumerate(teams):
        for user in team:
            rating, _ = Rating.objects.get_or_create(
                user=user, game=queue.game, defaults={"mu": DEFAULT_MU, "sigma": DEFAULT_SIGMA}
            )
            score = Score(
                match=match,
                user=user,
                team=team_index,
                team_name=f"Team of {team[0].username}",
                score=scores[team_index] if scores is not None else None,
                score_confirmed=user in confirmed,
            )
            if rating_changes and user in rating_changes:
                mu, sigma = rating_changes[user]
                score.rating_after = mu
                score.rating_delta = mu - rating.mu
                score.sigma_before = rating.sigma
                score.sigma_after = sigma
                rating.mu, rating.sigma = mu, sigma
                rating.save()
            score.save()

    return match


class CsrfClient(Client):
    """
    A client that enforces CSRF checks and, like the SPA, sends the
    `csrftoken` cookie's current value in an `X-CSRFToken` header, so requests
    still pass after a login rotates the token.
    """

    def __init__(self, **defaults) -> None:
        super().__init__(enforce_csrf_checks=True, **defaults)

    def request(self, **request):
        if "HTTP_X_CSRFTOKEN" not in request and "csrftoken" in self.cookies:
            request["HTTP_X_CSRFTOKEN"] = self.cookies["csrftoken"].value
        return super().request(**request)


def csrf_client(user: User | None = None) -> CsrfClient:
    """
    A `CsrfClient` with a valid CSRF token, logged in as `user` if given. To
    test a failed check, override the header, e.g.
    `client.post(url, headers={"X-CSRFToken": ""})`.
    """
    client = CsrfClient()
    if user is not None:
        client.force_login(user)
    client.cookies["csrftoken"] = CSRF_TOKEN
    return client
