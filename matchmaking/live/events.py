"""
The live-updates protocol, version 1: the messages of the WebSocket at
/ws/v1/live and its close codes. docs/live-updates.md describes it.

Events only say what may have changed, never how: the app then fetches it
again through the API, which stays the only data contract. The frontend's
types for these messages are generated from the models below, through
`openapi.json`'s components, so after changing one, run
`pnpm --dir frontend api:gen`.

Additive changes (a new message type, a new field) stay in protocol 1: the
app ignores what it doesn't know, and so does the server. An incompatible
change needs a new path, /ws/v2/live, served next to this one for a while.
"""

from enum import IntEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel
from pydantic.json_schema import models_json_schema

PROTOCOL = 1


class CloseCode(IntEnum):
    """The server's own close codes, and what the app does about each."""

    # The socket reached its maximum age: reconnect at once, which
    # authenticates it again
    RECONNECT = 4000
    # This protocol version isn't served any more: reload the app
    PROTOCOL_RETIRED = 4400
    # Not signed in, or the session ended: stay off until the user changes
    UNAUTHORIZED = 4401
    # No such WebSocket path: a bug, so stay off
    NOT_FOUND = 4404
    # Live updates are off on this server (no Redis): poll
    PUSH_DISABLED = 4503


class LiveMessage(BaseModel):
    # Each message's `type` has a default, which would make it optional in the
    # generated TypeScript and break narrowing on it
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class LiveHello(LiveMessage):
    """The first message, once the socket receives its user's events."""

    type: Literal["hello"] = "hello"
    protocol: Literal[1] = PROTOCOL
    # The signed-in user this socket belongs to
    user_id: int
    # Seconds between the server's pings (a float: tests use fractions)
    ping_interval: float
    # Whether answering pings keeps my active search alive. Never yet
    keepalive: bool


class LivePing(LiveMessage):
    """Sent every `ping_interval` seconds. Answer with `pong`."""

    type: Literal["ping"] = "ping"


class LiveMatchmakingChanged(LiveMessage):
    """`GET /api/v1/matchmaking/status` may answer something new."""

    type: Literal["matchmaking.changed"] = "matchmaking.changed"


class LiveMatchChanged(LiveMessage):
    """`GET /api/v1/matches/{match_id}` may answer something new."""

    type: Literal["match.changed"] = "match.changed"
    match_id: int


class LiveServerMessage(
    RootModel[
        Annotated[
            LiveHello | LivePing | LiveMatchmakingChanged | LiveMatchChanged,
            Field(discriminator="type"),
        ]
    ]
):
    """Any message the server sends."""


class LivePong(LiveMessage):
    """The answer to every `ping`: the only message the app sends."""

    type: Literal["pong"] = "pong"


def openapi_components() -> dict[str, dict]:
    """
    The protocol's JSON schemas, named as OpenAPI components. In serialization
    mode, so each `type` is required.
    """
    models = [LiveServerMessage, LiveHello, LivePing, LiveMatchmakingChanged, LiveMatchChanged]
    _, schema = models_json_schema(
        [(model, "serialization") for model in [*models, LivePong]],
        ref_template="#/components/schemas/{model}",
    )
    return schema["$defs"]
