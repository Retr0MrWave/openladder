"""
Publishing live updates, from the app server's request handlers and from the
matchmaker's process alike. Messages go to the users' groups through the
channel layer (Redis), after the current transaction commits.

Publishing never fails a request or a tick: without a channel layer it does
nothing, and a send that fails or takes longer than `SEND_TIMEOUT` is logged
and dropped. The app polls anyway, so a lost message only delays an update.
"""

import asyncio
import hashlib
import logging
from collections.abc import Iterable
from functools import partial

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import transaction

from matchmaking.live.events import LiveMatchChanged, LiveMatchmakingChanged

logger = logging.getLogger(__name__)

# The budget for one transaction's messages: a Redis that hangs delays a
# request by this much at most
SEND_TIMEOUT = 1.0

# A message for the channel layer: (group, message)
type Message = tuple[str, dict]


def user_group(user_id: int) -> str:
    """The group that each socket of the user joins."""
    return f"user.{user_id}"


def session_hash(session_key: str) -> str:
    """
    Names a session in messages and in the sockets' state, so that no session
    key reaches Redis or a log.
    """
    return hashlib.sha256(session_key.encode()).hexdigest()[:32]


def notify_matchmaking(user_ids: Iterable[int]) -> None:
    """These users' matchmaking status may have changed. Sent after the transaction commits."""
    event = LiveMatchmakingChanged().model_dump()
    _publish(
        [(user_group(user_id), {"type": "live.event", "event": event}) for user_id in user_ids]
    )


def notify_match(match_id: int, user_ids: Iterable[int]) -> None:
    """
    The match changed: tell its players, `user_ids`, which the caller already
    has. Sent after the current transaction commits.
    """
    event = LiveMatchChanged(match_id=match_id).model_dump()
    _publish(
        [(user_group(user_id), {"type": "live.event", "event": event}) for user_id in user_ids]
    )


def notify_session_ended(user_id: int, session_key: str) -> None:
    """Close the user's sockets that were opened with this session."""
    message = {"type": "live.session_ended", "session": session_hash(session_key)}
    _publish([(user_group(user_id), message)])


def _publish(messages: list[Message]) -> None:
    if not settings.CHANNEL_LAYERS:
        return  # live updates are off
    unique = []
    for message in messages:
        if message not in unique:
            unique.append(message)
    # After the outermost transaction commits, so that a page that fetches on
    # the message sees the change, and a change rolled back sends nothing. At
    # once outside a transaction
    transaction.on_commit(partial(_send, unique), robust=True)


def _send(messages: list[Message]) -> None:
    try:
        async_to_sync(_send_all)(messages)
    except Exception:
        logger.warning("Couldn't publish live updates; pages fall back to polling", exc_info=True)


async def _send_all(messages: list[Message]) -> None:
    layer = get_channel_layer()
    async with asyncio.timeout(SEND_TIMEOUT):
        for group, message in messages:
            await layer.group_send(group, message)
