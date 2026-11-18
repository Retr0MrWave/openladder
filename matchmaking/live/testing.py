"""
Helpers for the live-updates tests: `LiveClient`, a browser tab's WebSocket
to the real ASGI application, and the in-memory channel layer that the tests
turn live updates on with (the test settings turn them off).

`channels.testing.WebsocketCommunicator` can't be imported without Daphne,
which this project doesn't use, so `LiveClient` is built on asgiref's
`ApplicationCommunicator`, as Channels' own is.
"""

import asyncio
import json
from unittest import mock

from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator
from channels.layers import get_channel_layer
from django.test import override_settings

from matchmaking.live.events import LiveServerMessage
from matchmaking.live.publish import user_group

IN_MEMORY_LAYER = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

# Long enough for a slow CI machine; the tests that wait for nothing use less
TIMEOUT = 1


def live_updates_on():
    """
    Turns live updates on with a new in-memory channel layer: Channels makes a
    new one whenever `CHANNEL_LAYERS` changes. Enter it in `setUp()` with
    `self.enterContext()`, so that each test gets its own.
    """
    return override_settings(CHANNEL_LAYERS=IN_MEMORY_LAYER)


class SocketClosed(Exception):
    def __init__(self, code: int):
        super().__init__(f"The socket closed with {code}")
        self.code = code


class LiveClient:
    """
    One WebSocket to `openladder.asgi.application`, through the origin check,
    the session and the router, for `async def` tests:

        async with LiveClient(cookies={"sessionid": key}) as live:
            self.assertTrue(await live.connect())
            hello = await live.receive_json()

    Every message it receives must be a valid `LiveServerMessage`.

    Create sessions outside the test's coroutine, such as in `setUp()` with
    `self.client.force_login()`: the ORM can't run on the event loop.
    """

    def __init__(
        self,
        path: str = "/ws/v1/live",
        *,
        cookies: dict[str, str] | None = None,
        origin: str | None = "http://testserver",
        host: str = "testserver",
        scheme: str = "ws",
    ):
        from openladder.asgi import application

        headers = [(b"host", host.encode())]
        if origin is not None:
            headers.append((b"origin", origin.encode()))
        if cookies:
            cookie = "; ".join(f"{name}={value}" for name, value in cookies.items())
            headers.append((b"cookie", cookie.encode()))
        self.scope = {
            "type": "websocket",
            "asgi": {"version": "3.0"},
            "scheme": scheme,
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
            "subprotocols": [],
        }
        self.communicator = ApplicationCommunicator(application, self.scope)
        # The code the server closed the socket with, or refused it with
        self.close_code: int | None = None
        self.disconnected = False
        # As Channels' communicator does: closing the database connection would
        # end the test's transaction, which the session lookup runs in
        self._no_closing = mock.patch("channels.db.close_old_connections", lambda: None)

    async def __aenter__(self):
        self._no_closing.start()
        return self

    async def __aexit__(self, *exc_info):
        try:
            if not self.disconnected:
                # As the server does once the socket has closed, whichever side closed it
                await self.disconnect(self.close_code or 1000)
        finally:
            self.communicator.stop(exceptions=False)
            self._no_closing.stop()

    async def connect(self) -> bool:
        """Opens the socket. Whether the server accepted the handshake."""
        await self.communicator.send_input({"type": "websocket.connect"})
        message = await self.communicator.receive_output(TIMEOUT)
        if message["type"] == "websocket.close":
            # Closed before accepting: the server answers the handshake with 403
            self.close_code = message.get("code") or 1000
            return False
        assert message["type"] == "websocket.accept", message
        return True

    async def receive_json(self, timeout: float = TIMEOUT) -> dict:
        """The next message. Raises `SocketClosed` if the server closes the socket instead."""
        message = await self.communicator.receive_output(timeout)
        if message["type"] == "websocket.close":
            self.close_code = message.get("code") or 1000
            raise SocketClosed(self.close_code)
        assert message["type"] == "websocket.send" and "text" in message, message
        data = json.loads(message["text"])
        # Exactly a protocol message: no field that the models don't describe
        assert LiveServerMessage.model_validate(data).model_dump() == data, data
        return data

    async def receive_close(self, timeout: float = TIMEOUT) -> int:
        """The code the server closes the socket with next, failing on any message before it."""
        try:
            message = await self.receive_json(timeout)
        except SocketClosed as closed:
            return closed.code
        raise AssertionError(f"Expected the socket to close, got {message}")

    async def receive_nothing(self, timeout: float = 0.1) -> bool:
        """Whether nothing arrives for `timeout` seconds."""
        return await self.communicator.receive_nothing(timeout)

    async def send_text(self, text: str) -> None:
        await self.communicator.send_input({"type": "websocket.receive", "text": text})

    async def send_bytes(self, data: bytes) -> None:
        await self.communicator.send_input({"type": "websocket.receive", "bytes": data})

    async def send_json(self, data) -> None:
        await self.send_text(json.dumps(data))

    async def disconnect(self, code: int = 1000) -> None:
        """Closes the socket from the client's side and waits for the server to finish."""
        self.disconnected = True
        await self.communicator.send_input({"type": "websocket.disconnect", "code": code})
        await self.communicator.wait(TIMEOUT)


def listen(user_id: int) -> str:
    """
    A new channel of the in-memory layer in the user's group, from which
    `received()` reads what was published to them.
    """
    layer = get_channel_layer()
    channel = async_to_sync(layer.new_channel)()
    async_to_sync(layer.group_add)(user_group(user_id), channel)
    return channel


def received(channel: str) -> list[dict]:
    """The messages waiting on a channel of the in-memory layer, without waiting for more."""
    return async_to_sync(_receive_all)(channel)


async def _receive_all(channel: str) -> list[dict]:
    layer = get_channel_layer()
    messages = []
    while True:
        try:
            async with asyncio.timeout(0.01):
                messages.append(await layer.receive(channel))
        except TimeoutError:
            return messages
