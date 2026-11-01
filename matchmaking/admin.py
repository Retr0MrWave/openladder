from django import forms
from django.contrib import admin

from .forms import MatchFormatField
from .models import FormatHandicap, Game, Match, Queue, Rating, Score, Ticket


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    list_display = ["game_name", "lower_score_wins"]


@admin.register(FormatHandicap)
class FormatHandicapAdmin(admin.ModelAdmin):
    """
    Handicaps are learned from results (see docs/ratings.md), so they are
    read-only. Deleting one, or its game, is allowed: the format starts over.
    """

    list_display = ["game", "team_sizes", "team_size", "mu", "sigma"]
    list_filter = ["game"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class QueueAdminForm(forms.ModelForm):
    # The admin builds the form for every field of `Queue` from this one
    match_format = MatchFormatField(
        help_text="Each team's size, separated by commas: 1,1 for 1v1, 2,2 for 2v2, "
        "1,1,1 for a three-way free-for-all."
    )


@admin.register(Queue)
class QueueAdmin(admin.ModelAdmin):
    form = QueueAdminForm


admin.site.register(Rating)
admin.site.register(Match)
admin.site.register(Score)
admin.site.register(Ticket)
