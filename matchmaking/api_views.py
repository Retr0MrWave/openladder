import json
import math
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http import HTTPStatus

import pydantic
from django.contrib.auth.decorators import login_required
from django.core.exceptions import BadRequest
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import Http404, get_object_or_404

from matchmaking import scoring
from matchmaking import utility as util
from matchmaking.api.matches import TeamNameIn, TeamScoreIn
from matchmaking.models import Match, Queue, Rating, Score, Ticket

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


def match_id_param(request) -> int:
    try:
        return int(request.POST["match_id"])
    except ValueError:
        raise BadRequest from None


def participant_match(request, *, for_update: bool = False) -> tuple:
    """
    The match in the `match_id` parameter: the match, its rows and the
    caller's row, from `scoring.get_match_for_participant()`. Raises `Http404`
    unless the caller is one of its players.
    """
    return scoring.get_match_for_participant(
        request.user, match_id_param(request), for_update=for_update
    )


@contextmanager
def locked_match(request) -> Iterator[tuple]:
    """
    `participant_match()`, locked for a change until the block ends. If the
    block raises, nothing is written.
    """
    with transaction.atomic():
        yield participant_match(request, for_update=True)


@login_required
@post_only(required_args=["match_id"])
def get_match_users(request):
    _, scores, _ = participant_match(request)
    users = []
    for score in scores:
        users.append(
            {"user_id": score.user_id, "username": score.user.username, "team": score.team}
        )

    return HttpResponse(json.dumps(users), content_type="application/json")


@login_required
@post_only(required_args=["match_id"])
def get_match_data(request):
    match, scores, score = participant_match(request)

    match_data = {
        "teams": [team.get() for team in util.make_teams(scores)],
        "has_concluded": match.has_concluded,
        "needs_confirmation": scoring.needs_confirmation(match, scores, score),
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


# The match endpoints below accept the same values as the JSON API and follow
# its rules (`matchmaking.scoring`). A change that the match's state doesn't
# allow is a 409, and a match that the caller isn't in is a 404.


@login_required
@post_only(required_args=["match_id", "team_name"])
def set_match_team_name(request):
    try:
        team_name = TeamNameIn(name=request.POST["team_name"]).name
    except pydantic.ValidationError:
        raise BadRequest from None

    try:
        with locked_match(request) as (match, scores, score):
            scoring.rename_team(match, scores, score, team_name)
    except scoring.MatchStateError:
        return HttpResponse(status=HTTPStatus.CONFLICT)

    return HttpResponse(status=HTTPStatus.OK)


@login_required
@post_only(required_args=["match_id", "team_num", "score"])
def set_match_score(request):
    """
    Report one team's score. Like reporting every team's score in the JSON
    API, it counts as the caller's confirmation, and everyone else has to
    confirm the result again.
    """
    try:
        team = TeamScoreIn(team_index=request.POST["team_num"], score=request.POST["score"])
    except pydantic.ValidationError:
        raise BadRequest from None

    try:
        with locked_match(request) as (match, scores, score):
            scoring.report_team_score(match, scores, score, team.team_index, team.score)
    except scoring.MatchStateError:
        return HttpResponse(status=HTTPStatus.CONFLICT)
    except scoring.TeamMismatch:
        raise Http404 from None

    return HttpResponse(status=HTTPStatus.OK)


@login_required
@post_only(required_args=["match_id", "correct"])
def set_score_confirmed(request):
    """
    Confirm the reported scores (`correct=true`) or reject them (anything
    else). Confirming a concluded match changes nothing.
    """
    try:
        with locked_match(request) as (match, scores, score):
            if request.POST["correct"] == "true":
                scoring.confirm_scores(match, scores, score, None)
            else:
                scoring.reject_scores(match, scores, None)
    except scoring.MatchStateError:
        return HttpResponse(status=HTTPStatus.CONFLICT)

    return HttpResponse(status=HTTPStatus.OK)
