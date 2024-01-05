from django.db import models
from django.conf import settings
from datetime import datetime


class Game(models.Model):
    game_id = models.AutoField(primary_key=True)
    game_name = models.CharField(max_length=15)
    field1_name = models.CharField(max_length=15, blank=True)
    field2_name = models.CharField(max_length=15, blank=True)
    field3_name = models.CharField(max_length=15, blank=True)

    def __str__(self):
        return self.game_name


class Rating(models.Model):
    rating_id = models.AutoField(primary_key=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    game = models.ForeignKey(Game, on_delete=models.CASCADE)
    mu = models.FloatField()
    sigma = models.FloatField()

    def __str__(self):
        return '{} {}'.format(self.user, self.game)


class Queue(models.Model):
    queue_id = models.AutoField(primary_key=True)
    game = models.ForeignKey(Game, on_delete=models.CASCADE)
    queue_name = models.CharField(max_length=15)
    match_format = models.CharField(max_length=15)

    def __str__(self):
        return '{} {}'.format(self.game.game_name, self.queue_name)


class Match(models.Model):
    match_id = models.AutoField(primary_key=True)
    queue = models.ForeignKey(Queue, on_delete=models.CASCADE)
    timestamp = models.DateTimeField()
    has_concluded = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = 'matches'


class Score(models.Model):
    score_id = models.AutoField(primary_key=True)
    match = models.ForeignKey(Match, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    team = models.IntegerField()
    team_name = models.CharField(max_length=100, blank=True, null=True)
    score = models.IntegerField(blank=True, null=True)
    rating_after = models.FloatField(blank=True, null=True)
    rating_delta = models.FloatField(blank=True, null=True)
    score_confirmed = models.BooleanField(default=False)
    stat1 = models.FloatField(blank=True, null=True)
    stat2 = models.FloatField(blank=True, null=True)
    stat3 = models.FloatField(blank=True, null=True)


class Ticket(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE)
    queue = models.ForeignKey(Queue, on_delete=models.CASCADE)
    timestamp = models.DateTimeField(default=datetime.now)
    upd_timestamp = models.DateTimeField(default=datetime.now)

    def __str__(self):
        return str(self.user)
