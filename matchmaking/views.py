import math

from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import redirect, render

from matchmaking import utility as util
from matchmaking.models import *
from matchmaking.utility import ListItem

# All views are methods which fetch data needed for a template and then serving that template with the context
# Views with more complicated processing in them have separate annotation


@login_required
def homepage(request):
    queue_data = util.get_queueing_data(request)
    user_first_name = request.user.first_name
    return render(request, "homepage.html", locals())


def register(request):
    if request.method == "POST":
        form = UserCreationForm(request.POST)
        if form.is_valid():
            form.save()

            messages.info(request, "Thanks for registering. You are now logged in.")
            new_user = authenticate(
                username=form.cleaned_data["username"],
                password=form.cleaned_data["password1"],
            )
            login(request, new_user)
            return redirect("home")
    else:
        form = UserCreationForm()

    context = {"form": form}
    return render(request, "registration/register.html", context)


@login_required
def list_games(request):
    queue_data = util.get_queueing_data(request)
    games = list(Game.objects.all())
    games_list = []
    for game in games:
        has_icon, icon_url = util.get_icon(game.game_id)
        game_item = ListItem(
            f"/matchmaking/{game.game_id}/",
            game.game_id,
            game.game_name,
            has_icon=has_icon,
            icon_url=icon_url,
        )
        games_list.append(game_item)
    title = "Select a game"
    return render(request, "matchmaking/games/games_list.html", locals())


@login_required
def list_queues(request, game_id):
    queue_data = util.get_queueing_data(request)
    queues = list(Queue.objects.filter(game_id=game_id))
    queue_list = []
    for queue in queues:
        has_icon, icon_url = util.get_icon(queue.game_id, queue.queue_id)

        queue_item = ListItem(
            f"/matchmaking/{queue.game_id}/{queue.queue_id}/",
            queue.queue_id,
            queue.queue_name,
            has_icon=has_icon,
            icon_url=icon_url,
        )
        queue_list.append(queue_item)
    game_name = Game.objects.get(game_id=game_id).game_name
    title = f"Select {game_name} queue"
    return render(request, "matchmaking/queue/queue_list.html", locals())


@login_required
def queue_status(request):
    queue_data = util.get_queueing_data(request)
    return render(request, "matchmaking/matchmaking.html", locals())


@login_required
def match_room(request, match_id):
    match = Match.objects.get(match_id=match_id)
    scores = Score.objects.filter(match=match)
    teams = util.make_teams(scores)

    user_team = -1
    for team in teams:
        try:
            index = team.users.index(request.user)
            user_team = teams.index(team)
        except ValueError:
            pass

    return render(request, "matchmaking/match/match_room.html", locals())


@login_required
def found_match(request):
    match_id = Match.objects.get(score__user=request.user, has_concluded=False).match_id
    return redirect(f"/matchmaking/match/{match_id}")


@login_required
def stats_home(request):
    games = list(Game.objects.all())
    games_list = []
    for game in games:
        has_icon, icon_url = util.get_icon(game.game_id)
        game_item = ListItem(
            f"/stats/{game.game_id}/",
            game.game_id,
            game.game_name,
            has_icon=has_icon,
            icon_url=icon_url,
        )
        games_list.append(game_item)
    return render(request, "stats/stats.html", locals())


# In addition to usual context fetching, this view also sorts everyone in the game by their rating
# And
@login_required
def game_stats(request, game_id):
    game_name = Game.objects.get(game_id=game_id).game_name
    ratings = list(Rating.objects.filter(game_id=game_id).order_by("-mu"))
    leaderboard = []
    for rating in ratings:
        leaderboard.append(
            {
                "pos": ratings.index(rating) + 1,
                "name": rating.user.username,
                "rating": math.floor(rating.mu * 100) if rating.mu is not None else 0,
                "bold": rating.user == request.user,
            }
        )
    print(leaderboard)
    return render(request, "stats/game_stats.html", locals())
