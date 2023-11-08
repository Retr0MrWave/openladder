from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.templatetags.static import static
from django.shortcuts import render, redirect, reverse, HttpResponse
from matchmaking.models import *
from datetime import datetime, timezone


def api_view(func):
    def wrapper(*args, **kwargs):
        request = args[0]
        if request.method != "POST":
            return HttpResponse(status=400)
        else:
            return func(*args, **kwargs)

    return wrapper


@login_required
def homepage(request):
    user_first_name = request.user.first_name
    return render(request, 'homepage.html', locals())


def get_icon(game_id, queue_id: int = -1) -> tuple:
    lookup = {
        1: {
            -1: static('img/Utility/white/ping_pong_white.png'),  # icon of the game itself

            1: static('img/Utility/white/person_white.svg'),
            2: static('img/Utility/white/group_white.svg')
        }
    }
    if game_id not in lookup:
        return False, ''
    if queue_id not in lookup[game_id]:
        return False, ''
    return True, lookup[game_id][queue_id]


def register(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            new_user = form.save()

            messages.info(request, "Thanks for registering. You are now logged in.")
            new_user = authenticate(username=form.cleaned_data['username'],
                                    password=form.cleaned_data['password1'],
                                    )
            login(request, new_user)
            return redirect('home')
    else:
        form = UserCreationForm()

    context = {'form': form}
    return render(request, 'registration/register.html', context)


class ListItem:
    def __init__(self, url, _id, name, description: str = None, has_icon: bool = False, icon_url: str = None):
        self.url = url
        self.id = _id
        self.name = name
        self.description = description
        self.has_icon = has_icon
        self.icon_url = icon_url


@login_required
def list_games(request):
    games = list(Game.objects.all())
    games_list = []
    for game in games:
        has_icon, icon_url = get_icon(game.game_id)
        game_item = ListItem(f'/matchmaking/{game.game_id}/', game.game_id, game.game_name,
                             has_icon=has_icon, icon_url=icon_url)
        games_list.append(game_item)
    title = 'Select a game'
    return render(request, 'matchmaking/games/games_list.html', locals())


@login_required
def list_queues(request, game_id):
    queues = list(Queue.objects.filter(game_id=game_id))
    queue_list = []
    for queue in queues:
        has_icon, icon_url = get_icon(queue.game_id, queue.queue_id)

        queue_item = ListItem(f'/matchmaking/{queue.game_id}/{queue.queue_id}/', queue.queue_id, queue.queue_name,
                              has_icon=has_icon, icon_url=icon_url)
        queue_list.append(queue_item)
    game_name = Game.objects.get(game_id=game_id).game_name
    title = f'Select {game_name} queue'
    return render(request, 'matchmaking/queue/queue_list.html', locals())


@login_required
def queue_view(request, game_id, queue_id):
    game = Game.objects.get(game_id=game_id)
    queue = Queue.objects.get(queue_id=queue_id)
    return render(request, 'queue_home.html', locals())


@login_required
@api_view
def start_queueing(request):
    if 'queue_id' in request.POST:
        queue_id = int(request.POST['queue_id'])
        if Queue.objects.filter(queue_id=queue_id).exists():
            # Create a Rating object for this player for this game if it is missing
            if not Rating.objects.filter(user_id=request.user.id, game__queue__queue_id=queue_id).exists():
                new_rating = Rating(user=request.user,
                                    game=Queue.objects.get(queue_id=queue_id).game,
                                    mu=25.000,
                                    sigma=8.333)
                new_rating.save()

            # If player is already queueing, remove the old ticket
            if Ticket.objects.filter(user_id=request.user.id).exists():
                Ticket.objects.filter(user_id=request.user.id).delete()

            new_ticket = Ticket(user=request.user,
                                queue_id=queue_id,
                                timestamp=datetime.now(timezone.utc),
                                upd_timestamp=datetime.now(timezone.utc))
            new_ticket.save()
    return HttpResponse(status=204)


@login_required
@api_view
def stop_queueing(request):
    if Ticket.objects.filter(user_id=request.user.id).exists():
        Ticket.objects.filter(user_id=request.user.id).delete()

    return HttpResponse(status=204)


@login_required
def queue_status(request):
    is_queueing = Ticket.objects.filter(user=request.user).exists()
    if is_queueing:
        ticket = Ticket.objects.get(user=request.user)
        timestamp = ticket.timestamp
        queue_full_name = '{} {}'.format(ticket.queue.game.game_name, ticket.queue.queue_name)
    return render(request, 'matchmaking/queue/queue_status.html', locals())


@login_required
@api_view
def keep_alive(request):
    if Ticket.objects.filter(user=request.user).exists():
        Ticket.objects.get(user=request.user).upd_timestamp = datetime.now(timezone.utc)
        return HttpResponse(status=200, content_type='text/plain', content='searching')

    if Score.objects.filter(user=request.user, score__isnull=True).exists():
        return HttpResponse(status=200, content_type='text/plain', content='found')

    return HttpResponse(status=200, content_type='text/plain', content='not_searching')


@login_required
def player_list(request, match_id):
    match = Match.objects.get(match_id=match_id)
    scores = Score.objects.filter(match=match)
    teams = []
    for score in scores:
        if score.team >= len(teams):
            teams.append([score.user])
        else:
            teams[score.team].append(score.user)

    return render(request, 'matchmaking/match/player_list.html', locals())
