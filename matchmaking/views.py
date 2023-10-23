from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.shortcuts import render, redirect
from matchmaking.models import Game, Queue


@login_required
def homepage(request):
    user_first_name = request.user.first_name
    return render(request, 'homepage.html', locals())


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
    def __init__(self, url, text):
        self.url = url
        self.text = text


def list_games(request):
    games = list(Game.objects.all())
    itemlist = []
    for game in games:
        itemlist.append(ListItem('/matchmaking/{}/'.format(game.game_id), game.game_name))
    title = 'Select a game'
    return render(request, 'list.html', locals())


def list_queues(request, game_id):
    queues = list(Queue.objects.filter(game_id=game_id))
    itemlist = []
    for queue in queues:
        itemlist.append(ListItem('/matchmaking/{}/{}/'.format(queue.game_id, queue.queue_id), queue.queue_name))
    title = 'Select ' + Game.objects.get(game_id=game_id).game_name + ' queue'
    return render(request, 'list.html', locals())


def queue_view(request, game_id, queue_id):
    game = Game.objects.get(game_id=game_id)
    queue = Queue.objects.get(queue_id=queue_id)
    return render(request, 'queue_home.html', locals())
