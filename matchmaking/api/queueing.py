"""
The logged-in user's matchmaking state: searching in a queue, matched, or
neither.

Searching means having a ticket. A ticket is active while heartbeats keep
arriving at least every `KEEP_ALIVE_TIME`, and only active tickets can be
matched. A ticket without recent heartbeats is paused: it stays until the user
resumes the search (joining the queue again, which restarts the wait) or stops
it, or until the matchmaker expires it after `TICKET_EXPIRY`. A heartbeat never
resumes a paused search.

Every endpoint returns the same `MatchmakingStatusOut`, so the client can
update its state from any response. Starting, switching, resuming and stopping
a search tell the user's other tabs and devices (`matchmaking.live`); a
heartbeat changes nothing they show.
"""

from datetime import datetime, timedelta
from enum import StrEnum

from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import ValidationError

from matchmaking.api.common import current_match, queue_ref
from matchmaking.api.errors import error_responses, field_error
from matchmaking.api.schemas import QueueRefOut
from matchmaking.live import notify_matchmaking
from matchmaking.matchmaker import KEEP_ALIVE_TIME
from matchmaking.models import Queue, Rating, Ticket
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

router = Router(tags=["matchmaking"])


class MatchmakingStatus(StrEnum):
    not_searching = "not_searching"
    searching = "searching"  # with an active or a paused ticket
    match_found = "match_found"


class TicketIn(Schema):
    queue_id: int


class TicketOut(Schema):
    queue: QueueRefOut
    queued_at: datetime  # when the wait started; the matchmaker favours long waits
    waited_seconds: int  # whole seconds since queued_at, by the server's clock
    last_heartbeat_at: datetime
    is_active: bool  # false: paused, until the user joins the queue again or leaves it


class MatchmakingStatusOut(Schema):
    status: MatchmakingStatus  # searching > match_found > not_searching
    ticket: TicketOut | None  # set exactly when searching
    current_match_id: int | None  # my newest unconcluded match, whatever the status


def active_since(now: datetime) -> datetime:
    """
    The oldest heartbeat that keeps a ticket active at `now`. The matchmaker's
    `tick()` uses the same cutoff to pick the tickets it matches.
    """
    return now - KEEP_ALIVE_TIME


def ticket_out(ticket: Ticket, now: datetime) -> dict:
    """A ticket, with its queue and game loaded, as `TicketOut`."""
    return {
        "queue": queue_ref(ticket.queue),
        "queued_at": ticket.timestamp,
        "waited_seconds": max(0, (now - ticket.timestamp) // timedelta(seconds=1)),
        "last_heartbeat_at": ticket.upd_timestamp,
        "is_active": ticket.upd_timestamp >= active_since(now),
    }


def matchmaking_status(user, now: datetime) -> dict:
    """`user`'s matchmaking state at `now` as `MatchmakingStatusOut`, in 2 queries."""
    ticket = Ticket.objects.filter(user=user).select_related("queue__game").first()
    match = current_match(user)
    if ticket is not None:
        status = MatchmakingStatus.searching
    elif match is not None:
        status = MatchmakingStatus.match_found
    else:
        status = MatchmakingStatus.not_searching
    return {
        "status": status,
        "ticket": ticket_out(ticket, now) if ticket is not None else None,
        "current_match_id": match.pk if match is not None else None,
    }


@router.get("/matchmaking/status", response={200: MatchmakingStatusOut, **error_responses(401)})
def get_matchmaking_status(request: HttpRequest):
    """
    My matchmaking state. Unlike a heartbeat, it doesn't keep my ticket
    active.
    """
    return matchmaking_status(request.user, timezone.now())


@router.put(
    "/matchmaking/ticket",
    response={200: MatchmakingStatusOut, **error_responses(401, 403, 422)},
)
def join_queue(request: HttpRequest, payload: TicketIn):
    """
    Start searching in a queue, switch to another queue, or resume a paused
    search.

    Joining the queue I'm actively searching in again only counts as a
    heartbeat, so retries don't restart the wait. Otherwise the wait starts
    now. Joining is allowed during an unconcluded match.
    """
    queue = Queue.objects.select_related("game").filter(pk=payload.queue_id).first()
    if queue is None:
        raise ValidationError(
            [field_error(["body", "payload", "queue_id"], "Queue not found", "does_not_exist")]
        )

    me, now = request.user, timezone.now()
    # Single statements on the ticket, which the matchmaker may delete at any
    # moment, then the rating it needs to match me
    with transaction.atomic():
        refreshed = Ticket.objects.filter(
            user=me, queue=queue, upd_timestamp__gte=active_since(now)
        ).update(upd_timestamp=now)
        if not refreshed:
            Ticket.objects.update_or_create(
                user=me, defaults={"queue": queue, "timestamp": now, "upd_timestamp": now}
            )
            notify_matchmaking([me.pk])
        Rating.objects.get_or_create(
            user=me, game=queue.game, defaults={"mu": DEFAULT_MU, "sigma": DEFAULT_SIGMA}
        )
    return matchmaking_status(me, now)


@router.delete(
    "/matchmaking/ticket", response={200: MatchmakingStatusOut, **error_responses(401, 403)}
)
def leave_queue(request: HttpRequest):
    """
    Stop searching, whether the search is active or paused. If the
    matchmaker has already matched me, the response says `match_found`.
    """
    me = request.user
    with transaction.atomic():
        deleted, _ = Ticket.objects.filter(user=me).delete()
        if deleted:
            notify_matchmaking([me.pk])
    return matchmaking_status(me, timezone.now())


@router.post(
    "/matchmaking/heartbeat", response={200: MatchmakingStatusOut, **error_responses(401, 403)}
)
def send_heartbeat(request: HttpRequest):
    """
    Keep my active search active, and get my matchmaking state. Send it every
    few seconds while searching: the search pauses after 30 seconds without
    one.

    It never resumes a paused search or starts a new one.
    """
    me, now = request.user, timezone.now()
    with transaction.atomic():
        Ticket.objects.filter(user=me, upd_timestamp__gte=active_since(now)).update(
            upd_timestamp=now
        )
    return matchmaking_status(me, now)
