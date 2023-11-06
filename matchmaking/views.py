from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.shortcuts import render, redirect, reverse, HttpResponse
from matchmaking.models import Game, Queue, Ticket, Rating
from datetime import datetime
from matchmaking import matchmaker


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


@login_required
def list_games(request):
    games = list(Game.objects.all())
    itemlist = []
    for game in games:
        itemlist.append(ListItem('/matchmaking/{}/'.format(game.game_id), game.game_name))
    title = 'Select a game'
    return render(request, 'list.html', locals())


@login_required
def list_queues(request, game_id):
    queues = list(Queue.objects.filter(game_id=game_id))
    itemlist = []
    for queue in queues:
        itemlist.append(ListItem('/matchmaking/{}/{}/'.format(queue.game_id, queue.queue_id), queue.queue_name))
    title = 'Select ' + Game.objects.get(game_id=game_id).game_name + ' queue'
    return render(request, 'list.html', locals())


@login_required
def queue_view(request, game_id, queue_id):
    game = Game.objects.get(game_id=game_id)
    queue = Queue.objects.get(queue_id=queue_id)
    return render(request, 'queue_home.html', locals())


@login_required
def start_queueing(request):
    if 'queue_id' in request.GET:
        queue_id = int(request.GET['queue_id'])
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
                                timestamp=datetime.now())
            new_ticket.save()
    return redirect(reverse('status'))


@login_required
def stop_queueing(request):
    if Ticket.objects.filter(user_id=request.user.id).exists():
        Ticket.objects.filter(user_id=request.user.id).delete()

    return redirect(reverse('status'))


@login_required
def queue_status(request):
    is_queueing = Ticket.objects.filter(user=request.user).exists()
    if is_queueing:
        ticket = Ticket.objects.get(user=request.user)
        timestamp = ticket.timestamp
        queue_full_name = '{} {}'.format(ticket.queue.game.game_name, ticket.queue.queue_name)
    return render(request, 'queue_status.html', locals())


@login_required
def mm_tick(request):
    matchmaker.tick()
    return HttpResponse(status=204)
