import enum
import math
import time
from datetime import UTC, datetime

from django.conf import settings
from django.core import serializers
from django.templatetags.static import static

from matchmaking.models import *


def not_in(key_list, dictionary):
    for key in key_list:
        if key not in dictionary:
            return True
    return False


class QueueingStatus(enum.Enum):
    NOT_SEARCHING = "not_searching"
    SEARCHING = "searching"
    MATCH_FOUND = "match_found"
    CANCELED = "canceled"


# Function returns the path to the icon for a certain game or queue
def get_icon(game_id, queue_id: int = -1) -> tuple:
    lookup = {
        1: {
            -1: static("img/Utility/white/ping_pong_white.png"),  # icon of the game itself
            1: static("img/Utility/white/person_white.svg"),
            2: static("img/Utility/white/group_white.svg"),
        }
    }
    if game_id not in lookup:
        return False, ""
    if queue_id not in lookup[game_id]:
        return False, ""
    return True, lookup[game_id][queue_id]


class ListItem:
    def __init__(
        self, url, _id, name, description: str = None, has_icon: bool = False, icon_url: str = None
    ):
        self.url = url
        self.id = _id
        self.name = name
        self.description = description
        self.has_icon = has_icon
        self.icon_url = icon_url


def get_queueing_data(request, dump_data=False) -> dict:
    """
    Returns dict of significant information about queueing data:
        ``{'is_queueing', 'ticket', 'queueing_time' (relative), 'queue_full_name', 'status': QueueingStatus}``
    :param request: HttpRequest object
    :param dump_data: False by default, specify True if the queue data shouldn't be preserved as Ticket or
        datetime types (non-serializable sensitive types), but should be json-serialized beforehand
        (e.g. when required to dump data but there are objects json.dumps() does not support).
            `'Timestamp' field was deprecated and hence removed`
    :return: dict object
    """
    data = {
        "is_queueing": Ticket.objects.filter(user=request.user).exists(),
        "ticket": None,
        "queueing_time": None,
        "queue_full_name": None,
        "status": None,
    }

    if data["is_queueing"]:
        ticket = Ticket.objects.get(user=request.user)
        timestamp = ticket.timestamp

        data["status"] = get_and_update_ticket_status(
            request, True, ticket, update_ticket=False
        ).value
        data["ticket"] = ticket if not dump_data else serializers.serialize("json", [ticket])
        data["queueing_time"] = round(time.time() - timestamp.timestamp())
        data["queue_full_name"] = f"{ticket.queue.game.game_name} {ticket.queue.queue_name}"
    else:
        data["status"] = get_and_update_ticket_status(request, False, update_ticket=False).value

    return data


def get_and_update_ticket_status(
    request, is_queueing: bool = None, ticket: Ticket = None, update_ticket: bool = True
) -> QueueingStatus:
    """
    Utility method for getting ticket status.
    :param request: ``HttpRequest`` object.
    :param is_queueing: `[optional]` specify if the state of finding is known,
        function will skip db querying about queueing status.
    :param ticket: `[optional]` specify if you have already queried ``Ticket`` earlier, and you
        want to use it as base for getting status. (to not do double querying or custom ticket)
    :param update_ticket: Should timestamp of ticket be updated while parsing (update data that it was queried).
        True by default, specifying False will make this method only get ticket status.
    :return: ``QueueingStatus`` object: ``NOT_SEARCHING, SEARCHING, MATCH_FOUND`` or ``CANCELED``
    """
    if is_queueing is None:
        is_queueing = Ticket.objects.filter(user=request.user).exists()

    if is_queueing:
        if ticket is None:
            ticket = Ticket.objects.get(user=request.user)

        if update_ticket:
            ticket.upd_timestamp = datetime.now(UTC)
            ticket.save()

        return QueueingStatus.SEARCHING

    if Match.objects.filter(score__user=request.user, has_concluded=False).exists():
        return QueueingStatus.MATCH_FOUND

    return QueueingStatus.NOT_SEARCHING


class Team:
    users: list[settings.AUTH_USER_MODEL]

    def __init__(
        self, users: list[settings.AUTH_USER_MODEL], match_id: int, num: int, name: str, score: int
    ):
        self.users = users
        self.match_id = match_id
        self.num = num
        self.name = name
        self.score = score

    def serialize_users(self):
        data = []
        for user in self.users:
            content = {"user_id": user.id, "username": user.username, "first_name": user.first_name}
            data.append(content)
        return data

    def get(self):
        return {
            "users": self.serialize_users(),
            "match_id": self.match_id,
            "num": self.num,
            "name": self.name,
            "score": self.score,
        }


# Function organises players from a match into a list of dictionaries, each containing players of one team
def get_match_teams(match_id) -> list[dict]:
    scores = Score.objects.filter(match__match_id=match_id).select_related("match")
    return list([team.get() for team in make_teams(scores)])


def make_teams(scores: list[Score]) -> list[Team]:
    teams = []
    for score in scores:
        if score.team >= len(teams):
            teams.append(
                Team(
                    users=[],
                    match_id=score.match.match_id,
                    num=score.team,
                    name=score.team_name,
                    score=score.score,
                )
            )  # TODO: Make better team names
        teams[score.team].users.append(score.user)

    return teams


# Returns true if all scores for a match have been filled in, and false otherwise
def all_scores_not_none(match: Match) -> bool:
    scores = Score.objects.filter(match=match)
    for score in scores:
        if score.score is None:
            return False
    return True


# Returns true if all scores for a match have confirmed, and false otherwise
def all_scores_confirmed(match: Match) -> bool:
    scores = Score.objects.filter(match=match)
    for score in scores:
        if not score.score_confirmed:
            return False
    return True


# Returns rating history of a player in the format for chartjs
def rating_history(user, game: Game):
    scores = Score.objects.filter(user=user, match__queue__game=game).order_by("-match__timestamp")[
        :10
    ]
    res = []
    for score in scores:
        res.append(
            {
                "x": score.match.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "y": math.floor(score.rating_after * 100) if score.rating_after is not None else 0,
            }
        )
    return res[::-1]
