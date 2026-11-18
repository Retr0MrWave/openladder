"""
The protocol's messages, as the app reads them. Changing one of these shapes
breaks the app's types (`pnpm check`) once the schema is regenerated, and
older tabs until they reload: keep changes additive (`events.py`).
"""

import json

from django.test import SimpleTestCase
from pydantic import ValidationError

from matchmaking.api import api
from matchmaking.live.events import (
    LiveHello,
    LiveMatchChanged,
    LiveMatchmakingChanged,
    LivePing,
    LivePong,
    LiveServerMessage,
    openapi_components,
)


class MessageTests(SimpleTestCase):
    def test_shapes(self):
        for message, expected in [
            (
                LiveHello(user_id=7, ping_interval=25, keepalive=False),
                {
                    "type": "hello",
                    "protocol": 1,
                    "user_id": 7,
                    "ping_interval": 25.0,
                    "keepalive": False,
                },
            ),
            (LivePing(), {"type": "ping"}),
            (LiveMatchmakingChanged(), {"type": "matchmaking.changed"}),
            (LiveMatchChanged(match_id=3), {"type": "match.changed", "match_id": 3}),
            (LivePong(), {"type": "pong"}),
        ]:
            with self.subTest(message=type(message).__name__):
                self.assertEqual(json.loads(message.model_dump_json()), expected)

    def test_server_messages_by_type(self):
        message = LiveServerMessage.model_validate({"type": "match.changed", "match_id": 3})
        self.assertEqual(message.root, LiveMatchChanged(match_id=3))
        with self.assertRaises(ValidationError):
            LiveServerMessage.model_validate({"type": "pong"})
        with self.assertRaises(ValidationError):
            LiveServerMessage.model_validate({"type": "match.changed"})

    def test_fractions_of_a_second(self):
        # The tests ping every 0.05 seconds
        self.assertEqual(
            LiveHello(user_id=1, ping_interval=0.05, keepalive=False).ping_interval, 0.05
        )


class SchemaTests(SimpleTestCase):
    def test_every_type_is_required(self):
        # Otherwise the generated TypeScript makes it optional, and the app
        # can't tell the messages apart by it
        components = openapi_components()
        for name, schema in components.items():
            if "properties" not in schema:
                continue
            with self.subTest(name=name):
                self.assertIn("type", schema["required"])

    def test_the_server_messages_are_one_of_them(self):
        union = openapi_components()["LiveServerMessage"]
        self.assertEqual(union["discriminator"]["propertyName"], "type")
        self.assertEqual(
            [member["$ref"].rsplit("/", 1)[1] for member in union["oneOf"]],
            ["LiveHello", "LivePing", "LiveMatchmakingChanged", "LiveMatchChanged"],
        )

    def test_in_the_api_schema(self):
        schemas = api.get_openapi_schema()["components"]["schemas"]
        for name in openapi_components():
            with self.subTest(name=name):
                self.assertIn(name, schemas)
        # Next to the API's own
        self.assertIn("MatchOut", schemas)
