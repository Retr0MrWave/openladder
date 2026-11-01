"""
How ratings are shown, ranked and compared.

A `Rating` stores a skill estimate as `mu`, the most likely skill, and `sigma`,
how uncertain that estimate is. Players see one number instead: a conservative,
Elo-like rating based on `mu - 3 * sigma`, the skill a player very likely has
at least. It is scaled so that a new player shows 1500, and it rises as the
estimate gets more certain, so a couple of lucky wins can't put a newcomer at
the top of the leaderboard.

Players whose rating is still very uncertain are provisional: they are listed,
but not ranked.

This module is the only place that turns `mu` and `sigma` into displayed
values. (The old Django pages still show `floor(mu * 100)` until they are
removed.)
"""

from django.db.models import Expression, F, Q

# A new player's rating
DEFAULT_MU = 25.0
DEFAULT_SIGMA = 25 / 3

# The displayed rating is DISPLAY_BASE + DISPLAY_SCALE * ordinal, so a new
# player (ordinal 0) shows 1500
DISPLAY_BASE = 1500
DISPLAY_SCALE = 24

# Ratings with a larger sigma are provisional. Three quarters of a new
# player's sigma: a 1v1 player gets there after 10 even matches against
# players as new as they are (docs/ratings.md has the numbers)
PROVISIONAL_SIGMA = 6.25


def ordinal(mu: float, sigma: float) -> float:
    """The conservative skill estimate that ratings are ranked by."""
    return mu - 3 * sigma


def ordinal_expression() -> Expression:
    """`ordinal()` of a `Rating` in the database, e.g. `order_by(ordinal_expression().desc())`."""
    return F("mu") - 3 * F("sigma")


def display_rating(mu: float, sigma: float) -> int:
    """The rating players see."""
    return round(DISPLAY_BASE + DISPLAY_SCALE * ordinal(mu, sigma))


def display_rating_after(*, rating_after: float | None, sigma_after: float | None) -> int | None:
    """
    A player's displayed rating after a match, from the values stored on their
    `Score`. Like `display_delta()`, it is None until the match has concluded,
    and for matches that were rated before sigmas were stored.
    """
    if rating_after is None or sigma_after is None:
        return None
    return display_rating(rating_after, sigma_after)


def display_delta(
    *,
    rating_after: float | None,
    rating_delta: float | None,
    sigma_before: float | None,
    sigma_after: float | None,
) -> int | None:
    """
    How much a match changed a player's displayed rating, from the values
    stored on their `Score`.

    It is the difference of the displayed ratings, so the displayed values add
    up. It is None until the match has concluded, and for matches that were
    rated before sigmas were stored.
    """
    if None in (rating_after, rating_delta, sigma_before, sigma_after):
        return None
    mu_before = rating_after - rating_delta
    return display_rating(rating_after, sigma_after) - display_rating(mu_before, sigma_before)


def is_provisional(sigma: float) -> bool:
    """Whether a rating is still too uncertain to be ranked."""
    return sigma > PROVISIONAL_SIGMA


def provisional_q() -> Q:
    """`is_provisional()` as a filter on `Rating`s; `~provisional_q()` selects the established ones."""
    return Q(sigma__gt=PROVISIONAL_SIGMA)
