from django.conf import settings
from django.db import models
from django.utils import timezone

from matchmaking.validators import validate_match_format

# This file is a data dictionary that django uses to create the SQL database


class Icon(models.TextChoices):
    """
    The icons a game or queue can show. The API gives the key, and each UI maps
    it to its own image: frontend/src/lib/ui/icons.ts in the SPA, and
    `utility.ICON_IMAGES` on the old pages. A new key needs an image in both.
    """

    PING_PONG = "ping_pong", "Ping pong"
    PERSON = "person", "Person"
    GROUP = "group", "Group"


class Game(models.Model):
    game_id = models.AutoField(primary_key=True)
    game_name = models.CharField(max_length=15)
    lower_score_wins = models.BooleanField(
        default=False, help_text="Whether the lowest score wins a match, as in golf."
    )
    icon = models.CharField(max_length=20, choices=Icon, blank=True)

    def __str__(self):
        return self.game_name


class Rating(models.Model):
    rating_id = models.AutoField(primary_key=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    game = models.ForeignKey(Game, on_delete=models.CASCADE)
    mu = models.FloatField()
    sigma = models.FloatField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "game"], name="unique_rating_per_user_game"),
        ]

    def __str__(self):
        return f"{self.user} {self.game}"


class FormatHandicap(models.Model):
    """
    How much stronger or weaker the smaller teams of an uneven format are than
    the sum of their players' skills, e.g. the single player in a [1, 2] format.

    It is rated like a pseudo-player who plays for every team of `team_size`
    in a match with these team sizes, so the ratings learn the handicap from
    results. It starts at no advantage either way. See docs/ratings.md.
    """

    handicap_id = models.AutoField(primary_key=True)
    game = models.ForeignKey(Game, on_delete=models.CASCADE)
    # The format's team sizes from the smallest, e.g. [1, 2]
    team_sizes = models.JSONField()
    # The size of the teams it plays for: one smaller than the format's largest
    team_size = models.PositiveIntegerField()
    mu = models.FloatField()
    sigma = models.FloatField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["game", "team_sizes", "team_size"], name="unique_handicap_per_format"
            ),
        ]

    def __str__(self):
        return f"{self.game} {self.team_sizes}: teams of {self.team_size}"


class Queue(models.Model):
    queue_id = models.AutoField(primary_key=True)
    game = models.ForeignKey(Game, on_delete=models.CASCADE)
    queue_name = models.CharField(max_length=15)
    match_format = models.JSONField(
        validators=[validate_match_format],
        help_text="Each team's size, e.g. [2, 2] for two teams of two.",
    )
    icon = models.CharField(
        max_length=20,
        choices=Icon,
        blank=True,
        help_text="Usually a person for one-player teams, a group otherwise.",
    )

    def __str__(self):
        return f"{self.game.game_name} {self.queue_name}"


class Match(models.Model):
    match_id = models.AutoField(primary_key=True)
    queue = models.ForeignKey(Queue, on_delete=models.CASCADE)
    timestamp = models.DateTimeField()
    has_concluded = models.BooleanField(default=False)
    concluded_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name_plural = "matches"

    def __str__(self):
        return f"Match #{self.match_id}: {self.queue}"


class Score(models.Model):
    score_id = models.AutoField(primary_key=True)
    match = models.ForeignKey(Match, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    team = models.IntegerField()
    team_name = models.CharField(max_length=100, blank=True, default="")
    score = models.IntegerField(blank=True, null=True)
    rating_after = models.FloatField(blank=True, null=True)
    rating_delta = models.FloatField(blank=True, null=True)
    sigma_before = models.FloatField(blank=True, null=True)
    sigma_after = models.FloatField(blank=True, null=True)
    score_confirmed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["match", "user"], name="unique_score_per_match_user"),
        ]

    def __str__(self):
        return f"#{self.match.match_id}: {self.user}"


class Ticket(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE
    )
    queue = models.ForeignKey(Queue, on_delete=models.CASCADE)
    timestamp = models.DateTimeField(default=timezone.now)
    upd_timestamp = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return str(self.user)
