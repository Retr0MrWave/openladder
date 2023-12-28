import enum
import json
import time

from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.core import serializers
from django.templatetags.static import static
from django.shortcuts import render, redirect, reverse, HttpResponse
from matchmaking.models import *
from datetime import datetime, timezone
from http import HTTPStatus
from matchmaking import utility as util
from matchmaking.matchmaker import match_has_concluded, update_ratings


def post_only(func):
    def wrapper(*args, **kwargs):
        request = args[0]
        if request.method != "POST":
            return HttpResponse(HTTPStatus.BAD_REQUEST)
        else:
            return func(*args, **kwargs)

    return wrapper


@login_required
def api_get_queue_data(request):
    return HttpResponse(json.dumps(util.get_queueing_data(request, True)), content_type='application/json')


@login_required
@post_only
def stop_queueing(request):
    try:
        Ticket.objects.get(user_id=request.user.id).delete()
    except Ticket.DoesNotExist:
        pass

    return HttpResponse(status=HTTPStatus.NO_CONTENT)


@login_required
@post_only
def start_queueing(request):
    if 'queue_id' not in request.POST:
        return HttpResponse(status=HTTPStatus.BAD_REQUEST)

    print('start queueing', request)
    queue_id = int(request.POST['queue_id'])
    try:
        queue = Queue.objects.get(queue_id=queue_id)
        # Create a Rating object for this player for this game if it is missing
        if not Rating.objects.filter(user_id=request.user.id, game__queue=queue).exists():
            new_rating = Rating(user=request.user,
                                game=queue.game,
                                mu=25.000,
                                sigma=8.333)
            new_rating.save()

        # If player is already queueing, remove the old ticket
        try:
            Ticket.objects.filter(user_id=request.user.id).delete()
        except Ticket.DoesNotExist:
            pass

        new_ticket = Ticket(user=request.user,
                            queue_id=queue_id,
                            timestamp=datetime.now(timezone.utc),
                            upd_timestamp=datetime.now(timezone.utc))
        new_ticket.save()
    except Queue.DoesNotExist:
        return HttpResponse(status=HTTPStatus.BAD_REQUEST)

    return HttpResponse(status=HTTPStatus.NO_CONTENT)


@login_required
@post_only
def keep_alive(request):
    """
    Refreshes ticket's timestamp to keep alive queueing session.
    :param request: HttpRequest
    :return: Current queueing status, *HOWEVER IT'S STRONGLY NOT RECOMMENDED TO USE THIS RESPONSE TO REFRESH DATA ON
        INTERFACE, USE PERIODIC POLLING OF* ``api_get_queue_data()`` *INSTEAD*
    """
    return HttpResponse(status=HTTPStatus.OK, content_type='text/plain',
                        content=util.get_and_update_ticket_status(request).value)


@login_required
@post_only
def get_match_users(request):
    if 'match_id' not in request.POST:
        return HttpResponse(status=HTTPStatus.BAD_REQUEST)

    users = []
    for score in Score.objects.filter(match_id=request.POST['match_id']):
        users.append({
            'user_id': score.user_id,
            'username': score.user.username,
            'team': score.team
        })

    return HttpResponse(json.dumps(users), content_type='application/json')


@login_required
@post_only
def get_match_data(request):
    if 'match_id' not in request.POST:
        return HttpResponse(status=HTTPStatus.BAD_REQUEST)

    match_id = int(request.POST['match_id'])
    return HttpResponse(json.dumps(util.get_match_teams(match_id)), content_type='application/json')


@login_required
@post_only
def get_rating_data(request):
    if 'game_id' not in request.POST:
        return HttpResponse(status=HTTPStatus.BAD_REQUEST)

    game_id = int(request.POST['game_id'])
    rating_str = ''
    try:
        rating = int(Rating.objects.get(user=request.user, game_id=game_id).mu * 100)
        rating_str = str(rating)
    except Rating.DoesNotExist:
        rating_str = 'No rating'

    return HttpResponse(json.dumps({'rating': rating_str}), content_type='application/json')


@login_required
@post_only
def set_match_team_name(request):
    if 'match_id' not in request.POST or 'team_name' not in request.POST:
        return HttpResponse(status=HTTPStatus.BAD_REQUEST)

    match_id = int(request.POST['match_id'])
    team_name = request.POST['team_name']

    try:
        score = Score.objects.get(user=request.user, match_id=match_id)
    except Score.DoesNotExist:
        return HttpResponse(HTTPStatus.NOT_FOUND)

    for teammate in Score.objects.filter(match_id=match_id, team=score.team):
        teammate.team_name = team_name
        teammate.save()

    return HttpResponse(HTTPStatus.OK)


@login_required
@post_only
def set_match_score(request):
    for post_attr in ['match_id', 'team_num', 'score']:
        if post_attr not in request.POST:
            return HttpResponse(status=HTTPStatus.BAD_REQUEST)

    match_id = int(request.POST['match_id'])
    team_num = int(request.POST['team_num'])
    score = int(request.POST['score'])

    try:
        score_obj = Score.objects.get(match_id=match_id, team=team_num)
    except Score.DoesNotExist:
        return HttpResponse(HTTPStatus.NOT_FOUND)

    score_obj.score = score
    score_obj.save()

    match = Match.objects.get(match_id=match_id)
    print(request.POST)
    if match_has_concluded(match):
        update_ratings(match)

    return HttpResponse(HTTPStatus.OK)
