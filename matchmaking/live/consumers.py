"""
The live-updates WebSocket, /ws/v1/live: one per browser tab, which forwards
its user's events (docs/live-updates.md). It never reads or writes the app's
data: the events only tell the app what to fetch again.
"""

import asyncio
import json
import logging
import random

from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from matchmaking.live.events import CloseCode, LiveHello, LiveMessage, LivePing
from matchmaking.live.publish import user_group

logger = logging.getLogger(__name__)

# Up to this many seconds are added to `LIVE_MAX_AGE` at random, so that the
# sockets opened together after a deploy don't all reconnect together again
MAX_AGE_JITTER = 300

# Closed because of a server error: the app reconnects after a while
INTERNAL_ERROR = 1011


class LiveConsumer(AsyncWebsocketConsumer):
    """
    Joins the signed-in user's group (`user_group()`) and forwards the
    group's events. It pings every `LIVE_PING_INTERVAL` seconds and closes
    after `LIVE_MAX_AGE`, so that the app reconnects and the session is
    checked again.

    A socket outlives its session by that age at most, unless the user logs
    out, which closes the sockets of that session at once. Meanwhile it only
    says "this may have changed", and each fetch it causes is authorised on
    its own.
    """

    pinger: asyncio.Task | None = None

    async def connect(self):
        # Accept first, so the app sees the close codes below instead of 1006
        await self.accept()
        if self.channel_layer is None:
            await self.close(code=CloseCode.PUSH_DISABLED)
            return
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close(code=CloseCode.UNAUTHORIZED)
            return
        self.session_hash = self.scope["session_hash"]
        # The base class leaves them when the socket closes
        self.groups = [user_group(user.pk)]
        await self.channel_layer.group_add(self.groups[0], self.channel_name)
        # Only now: anything published from here on reaches this socket, and
        # the app fetches everything again when it gets this
        await self.send_message(
            LiveHello(user_id=user.pk, ping_interval=settings.LIVE_PING_INTERVAL, keepalive=False)
        )
        self.pinger = asyncio.create_task(self.ping_until_max_age())

    async def ping_until_max_age(self):
        """
        Ping now and then, which the app's liveness check waits for, join the
        group again each time, and close at the maximum age.
        """
        loop = asyncio.get_running_loop()
        interval = settings.LIVE_PING_INTERVAL
        end = loop.time() + settings.LIVE_MAX_AGE + random.uniform(0, MAX_AGE_JITTER)
        try:
            while (left := end - loop.time()) > interval:
                await asyncio.sleep(interval)
                # Neither the group's expiry nor a Redis restart unsubscribes
                # a socket for longer than an interval
                await self.channel_layer.group_add(self.groups[0], self.channel_name)
                await self.send_message(LivePing())
            await asyncio.sleep(left)
            await self.close(code=CloseCode.RECONNECT)
        except Exception:
            logger.warning("A live-updates socket failed; closing it", exc_info=True)
            await self.close(code=INTERNAL_ERROR)

    async def websocket_disconnect(self, message):
        if self.pinger is not None:
            self.pinger.cancel()
        # Leaves the groups, then stops the consumer
        await super().websocket_disconnect(message)

    async def receive(self, text_data=None, bytes_data=None):
        # `pong` needs nothing in protocol 1. Anything else is ignored, even
        # invalid JSON, so that a newer app can talk to an older server
        pass

    async def send_message(self, message: LiveMessage | dict):
        if isinstance(message, LiveMessage):
            message = message.model_dump()
        await self.send(text_data=json.dumps(message))

    # Messages from the channel layer, published by matchmaking.live.publish

    async def live_event(self, message):
        await self.send_message(message["event"])

    async def live_session_ended(self, message):
        if message["session"] == self.session_hash:
            await self.close(code=CloseCode.UNAUTHORIZED)


async def not_found(scope, receive, send):
    """Any other WebSocket path: accepted, then closed with 4404, so the app sees why."""
    if (await receive())["type"] == "websocket.connect":
        await send({"type": "websocket.accept"})
        await send({"type": "websocket.close", "code": CloseCode.NOT_FOUND})
