import json
import math
from datetime import UTC, datetime
from http import HTTPStatus

from django.contrib.auth.decorators import login_required
from django.core.exceptions import BadRequest
from django.http import HttpResponse
from django.shortcuts import Http404, get_object_or_404

from matchmaking import utility as util
from matchmaking.matchmaker import update_ratings
from matchmaking.models import *

# This file contains views which, instead of serving a webpage, return some data in JSON format, usually for
# processing by JavaScript on the front end to allow for dynamic elements


def post_only(required_args: list = None):
    def post_only_decorator(func):
        def wrapper(*args, **kwargs):
            request = args[0]
            if request.method != "POST":
                raise BadRequest
            if required_args is not None and util.not_in(required_args, request.POST):
                raise BadRequest

            return func(*args)

        return wrapper

    return post_only_decorator


@login_required
def api_get_queue_data(request):
    return HttpResponse(
        json.dumps(util.get_queueing_data(request, True)), content_type="application/json"
    )


@login_required
@post_only()
def stop_queueing(request):
    try:
        Ticket.objects.get(user_id=request.user.id).delete()
    except Ticket.DoesNotExist:
        pass

    return HttpResponse(status=HTTPStatus.OK)


@login_required
@post_only(required_args=["queue_id"])
def start_queueing(request):
    queue_id = int(request.POST["queue_id"])

    queue = get_object_or_404(Queue, queue_id=queue_id)
    # Create a Rating object for this player for this game if it is missing
    if not Rating.objects.filter(user_id=request.user.id, game__queue=queue).exists():
        new_rating = Rating(user=request.user, game=queue.game, mu=25.000, sigma=8.333)
        new_rating.save()

    # If player is already queueing, remove the old ticket
    Ticket.objects.filter(user_id=request.user.id).delete()

    Ticket.objects.create(
        user=request.user,
        queue_id=queue_id,
        timestamp=datetime.now(UTC),
        upd_timestamp=datetime.now(UTC),
    )

    return HttpResponse(status=HTTPStatus.OK)


@login_required
@post_only()
def keep_alive(request):
    """
    Refreshes ticket's timestamp to keep alive queueing session.
    :param request: HttpRequest
    :return: Current queueing status, *HOWEVER IT'S STRONGLY NOT RECOMMENDED TO USE THIS RESPONSE TO REFRESH DATA ON
        INTERFACE, USE PERIODIC POLLING OF* ``api_get_queue_data()`` *INSTEAD*
    """
    return HttpResponse(util.get_and_update_ticket_status(request).value, content_type="text/plain")


@login_required
@post_only(required_args=["match_id"])
def get_match_users(request):
    users = []
    for score in Score.objects.filter(match_id=request.POST["match_id"]):
        users.append(
            {"user_id": score.user_id, "username": score.user.username, "team": score.team}
        )

    return HttpResponse(json.dumps(users), content_type="application/json")


@login_required
@post_only(required_args=["match_id"])
def get_match_data(request):
    match_id = int(request.POST["match_id"])
    match = Match.objects.get(match_id=match_id)
    score = Score.objects.get(match=match, user=request.user)

    match_data = {
        "teams": util.get_match_teams(match_id),
        "has_concluded": match.has_concluded,
        "needs_confirmation": (
            not score.score_confirmed
            and util.all_scores_not_none(match)
            and not match.has_concluded
        ),
    }

    return HttpResponse(json.dumps(match_data), content_type="application/json")


@login_required
@post_only(required_args=["game_id"])
def get_rating_data(request):
    game_id = int(request.POST["game_id"])
    try:
        rating = math.floor(Rating.objects.get(user=request.user, game_id=game_id).mu * 100)
        rating_str = str(rating)
    except Rating.DoesNotExist:
        rating_str = "No rating"

    return HttpResponse(json.dumps({"rating": rating_str}), content_type="application/json")


@login_required
@post_only()
def get_match_history(request):
    matches = Match.objects.filter(score__user=request.user).order_by("-timestamp")

    if "game_id" in request.POST:
        matches = matches.filter(queue__game=int(request.POST["game_id"]))

    if "num_per_page" in request.POST:
        if "page" in request.POST:
            start = int(request.POST["page"]) * int(request.POST["num_per_page"])
        else:
            start = 0
        end = start + int(request.POST["num_per_page"])

        matches = matches[start:end]

    scores = Score.objects.filter(user=request.user, match__in=list(matches))
    res = []
    for score in scores:
        res_match = {"match_id": score.match_id}
        if score.match.has_concluded:
            res_match["status"] = "concluded"
        else:
            res_match["status"] = "in_progress"

        res_match["rating_after"] = (
            math.floor(score.rating_after * 100) if score.rating_after is not None else 0
        )
        res_match["rating_delta"] = (
            math.floor(score.rating_delta * 100) if score.rating_delta is not None else 0
        )

        res_match["timestamp"] = score.match.timestamp.strftime("%d/%m/%Y, %H:%M:%S")
        res_match["queue"] = str(score.match.queue)
        res.append(res_match)

    res = res[::-1]

    return HttpResponse(json.dumps(res), content_type="application/json")


@login_required
@post_only()
def get_user_stats(request):
    try:
        most_played_game = Rating.objects.filter(user=request.user).order_by("-mu")[0].game
    except IndexError:
        return HttpResponse(status=HTTPStatus.NOT_FOUND)

    rank = (
        list(Rating.objects.filter(game=most_played_game).order_by("-mu")).index(
            Rating.objects.get(user=request.user, game=most_played_game)
        )
        + 1
    )

    num_matches = len(Match.objects.filter(score__user=request.user, queue__game=most_played_game))

    return HttpResponse(
        json.dumps(
            {
                "most_played_game_id": most_played_game.game_id,
                "most_played_game": most_played_game.game_name,
                "rank": rank,
                "num_matches": num_matches,
            }
        ),
        content_type="application/json",
    )


@login_required
@post_only(required_args=["game_id"])
def get_game_stats(request):
    game_id = request.POST["game_id"]
    rating_history = util.rating_history(request.user, game_id)

    return HttpResponse(json.dumps(rating_history), content_type="application/json")


@login_required
@post_only(required_args=["match_id", "team_name"])
def set_match_team_name(request):
    match_id = int(request.POST["match_id"])
    team_name = request.POST["team_name"]

    try:
        score = Score.objects.get(user=request.user, match_id=match_id)
    except Score.DoesNotExist:
        raise Http404

    for teammate in Score.objects.filter(match_id=match_id, team=score.team):
        teammate.team_name = team_name
        teammate.save()

    return HttpResponse(status=HTTPStatus.OK)


@login_required
@post_only(required_args=["match_id", "team_num", "score"])
def set_match_score(request):
    match_id = int(request.POST["match_id"])
    team_num = int(request.POST["team_num"])
    score = int(request.POST["score"])

    score_filter = Score.objects.filter(match_id=match_id, team=team_num)
    if not score_filter:
        raise Http404

    for score_obj in score_filter:
        if score_obj.score is not None:
            return HttpResponse(HTTPStatus.CONFLICT)

        score_obj.score = score
        score_obj.save()

    try:
        user_score = Score.objects.get(user=request.user, match_id=match_id)
        user_score.score_confirmed = True
        user_score.save()
    except Score.DoesNotExist:
        pass

    return HttpResponse(status=HTTPStatus.OK)


@login_required
@post_only(required_args=["match_id", "correct"])
def set_score_confirmed(request):
    print(request.POST)
    try:
        score = Score.objects.get(user=request.user, match_id=request.POST["match_id"])
    except Score.DoesNotExist:
        raise Http404

    if request.POST["correct"] == "true":
        score.score_confirmed = True
        score.save()
    else:
        for s in Score.objects.filter(match_id=request.POST["match_id"]):
            s.score = None
            s.score_confirmed = False
            s.save()

    if util.all_scores_confirmed(score.match):
        update_ratings(score.match)
        score.match.has_concluded = True
        score.match.save()

    return HttpResponse(status=HTTPStatus.OK)
