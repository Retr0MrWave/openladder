from django.test import SimpleTestCase, override_settings

from matchmaking.live.events import CloseCode
from matchmaking.live.testing import LiveClient


class SameOriginTests(SimpleTestCase):
    """
    Handshakes from other sites are refused before anything else runs. Without
    live updates on, an accepted handshake then closes with 4503.
    """

    async def handshake(self, **kwargs) -> bool:
        async with LiveClient(**kwargs) as live:
            accepted = await live.connect()
            if accepted:
                self.assertEqual(await live.receive_close(), CloseCode.PUSH_DISABLED)
            else:
                # Closed before accepting: the server answers 403
                self.assertEqual(live.close_code, 1000)
            return accepted

    async def test_this_sites_pages(self):
        self.assertTrue(await self.handshake(origin="http://testserver", host="testserver"))

    async def test_over_tls(self):
        # uvicorn sets wss for a trusted proxy's X-Forwarded-Proto: https
        self.assertTrue(
            await self.handshake(origin="https://testserver", host="testserver", scheme="wss")
        )

    async def test_without_an_origin(self):
        self.assertFalse(await self.handshake(origin=None))

    async def test_another_sites_page(self):
        for origin in [
            "https://evil.example",
            "http://testserver.evil.example",
            "http://evil.example/http://testserver",
            "null",
            "",
        ]:
            with self.subTest(origin=origin):
                self.assertFalse(await self.handshake(origin=origin))

    async def test_another_scheme(self):
        # An https page never talks to plain ws, nor an http page to wss
        self.assertFalse(await self.handshake(origin="https://testserver", scheme="ws"))
        self.assertFalse(await self.handshake(origin="http://testserver", scheme="wss"))

    async def test_another_port(self):
        self.assertFalse(await self.handshake(origin="http://testserver:8080"))
        self.assertFalse(await self.handshake(origin="http://testserver", host="testserver:8080"))

    async def test_a_host_that_isnt_allowed(self):
        # Even when it matches the origin: a DNS rebinding attack would
        self.assertFalse(await self.handshake(origin="http://evil.example", host="evil.example"))

    @override_settings(CSRF_TRUSTED_ORIGINS=["https://ladder.example.org", "https://*.example.net"])
    async def test_trusted_origins(self):
        self.assertTrue(await self.handshake(origin="https://ladder.example.org"))
        self.assertTrue(await self.handshake(origin="https://app.example.net"))
        self.assertFalse(await self.handshake(origin="http://ladder.example.org"))
        self.assertFalse(await self.handshake(origin="https://example.org"))
        self.assertFalse(await self.handshake(origin="https://[app.example.net"))

    @override_settings(DEBUG=True, ALLOWED_HOSTS=[])
    async def test_the_vite_dev_server_in_debug_mode(self):
        # The proxy keeps the Host header, so it equals the page's origin
        self.assertTrue(await self.handshake(origin="http://localhost:5173", host="localhost:5173"))
        self.assertTrue(await self.handshake(origin="http://127.0.0.1:8000", host="127.0.0.1:8000"))
        self.assertFalse(await self.handshake(origin="http://evil.example", host="evil.example"))

    async def test_only_websockets(self):
        from openladder.asgi import application

        async def receive():
            return {"type": "http.request"}

        async def send(message):
            pass

        # HTTP goes to Django, never through the origin check
        with self.assertRaisesMessage(ValueError, "only handles WebSockets"):
            await application.application_mapping["websocket"]({"type": "http"}, receive, send)
