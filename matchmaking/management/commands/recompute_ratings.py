"""
Recompute every rating from scratch by replaying the match history.

Use it after changing how ratings are computed, and to move ratings from an
older rating system. Stop the matchmaker first; see docs/ratings.md.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.db.models.functions import Coalesce

from matchmaking.matchmaker import HANDICAP_MU, HANDICAP_SIGMA, update_ratings
from matchmaking.models import FormatHandicap, Game, Match, Rating, Score
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA, display_rating


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}es"


class Command(BaseCommand):
    help = (
        "Resets ratings and replays every concluded, fully confirmed match in the order "
        "the matches concluded, in one transaction. Stop the matchmaker first."
    )

    def add_arguments(self, parser):
        parser.add_argument("--game", type=int, metavar="ID", help="only this game's ratings")
        parser.add_argument(
            "--dry-run", action="store_true", help="show the changes without saving them"
        )

    def handle(self, *args, game=None, dry_run=False, **options):
        games = Game.objects.order_by("game_id")
        if game is not None:
            games = games.filter(pk=game)
            if not games.exists():
                raise CommandError(f"There is no game with ID {game}.")

        with transaction.atomic():
            for each in games:
                self.replay(each)
            if dry_run:
                transaction.set_rollback(True)

        if dry_run:
            self.stdout.write("Dry run: nothing was saved.")

    def replay(self, game: Game) -> None:
        # Lock the game's ratings, in the order that concluding a match locks
        # them, so no match concludes in the meantime
        ratings = Rating.objects.filter(game=game).select_related("user").order_by("rating_id")
        before = {
            rating.pk: display_rating(rating.mu, rating.sigma)
            for rating in ratings.select_for_update(of=("self",))
        }

        ratings.update(mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)
        FormatHandicap.objects.filter(game=game).update(mu=HANDICAP_MU, sigma=HANDICAP_SIGMA)
        Score.objects.filter(match__queue__game=game).update(
            rating_after=None, rating_delta=None, sigma_before=None, sigma_after=None
        )

        concluded = Match.objects.filter(queue__game=game, has_concluded=True)
        unconfirmed = Score.objects.filter(match=OuterRef("pk")).filter(
            Q(score=None) | Q(score_confirmed=False)
        )
        matches = (
            concluded.exclude(Exists(unconfirmed))
            .annotate(teams=Count("score__team", distinct=True))
            .filter(teams__gte=2)
            .select_related("queue__game")
            .order_by(Coalesce("concluded_at", "timestamp"), "match_id")
        )
        replayed = 0
        for match in matches:
            update_ratings(match)
            replayed += 1

        skipped = concluded.count() - replayed
        summary = f"{game}: replayed {plural(replayed, 'match')}"
        if skipped:
            summary += f", skipped {skipped} without every score reported and confirmed"
        self.stdout.write(summary + ".")

        # The displayed ratings that change. A player whose rating the replay
        # had to create had none before.
        for rating in ratings.order_by("user__username"):
            old, new = before.get(rating.pk, "none"), display_rating(rating.mu, rating.sigma)
            if old != new:
                self.stdout.write(f"  {rating.user.username}: {old} -> {new}")
