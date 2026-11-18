"""
The Docker and Compose files' safety rules, read from the files: no Docker
needed. CI's `compose` job runs the stack itself.
"""

import asyncio
import ipaddress
import re
from pathlib import Path

import yaml
from django.conf import settings
from django.test import SimpleTestCase
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

ROOT = Path(settings.BASE_DIR)


def lines(path: Path) -> list[str]:
    """The file's lines without comments and blank lines."""
    stripped = (line.split("#", 1)[0].strip() for line in path.read_text().splitlines())
    return [line for line in stripped if line]


def load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


COMPOSE = load_yaml(ROOT / "compose.yaml")
OWN_PROXY = load_yaml(ROOT / "deploy" / "compose.own-proxy.yaml")
SERVICES = COMPOSE["services"]
APP_SERVICES = ["migrate", "web", "matchmaker"]


class DockerignoreTests(SimpleTestCase):
    def setUp(self):
        self.patterns = lines(ROOT / ".dockerignore")

    def test_only_what_the_image_needs(self):
        # Everything is left out, then what the Dockerfile uses is let back in
        self.assertEqual(self.patterns[0], "*")
        let_in = {pattern[1:] for pattern in self.patterns if pattern.startswith("!")}
        self.assertEqual(
            let_in,
            {
                "manage.py",
                "pyproject.toml",
                "uv.lock",
                ".python-version",
                "openladder",
                "matchmaking",
                "frontend",
            },
        )

    def test_the_dockerfile_uses_only_what_is_let_in(self):
        dockerfile = (ROOT / "Dockerfile").read_text()
        sources = []
        for line in dockerfile.splitlines():
            words = line.split()
            if words[:1] == ["COPY"] and not any(w.startswith("--from") for w in words):
                sources += words[1:-1]
        sources += re.findall(r"--mount=type=bind,source=([^,\s]+)", dockerfile)
        self.assertGreater(len(sources), 5)
        let_in = {pattern[1:] for pattern in self.patterns if pattern.startswith("!")}
        for source in sources:
            with self.subTest(source=source):
                self.assertIn(source.rstrip("/").split("/")[0], let_in)

    def test_secrets_and_local_state_stay_out(self):
        # After the last exception, so they win; at any depth
        last_exception = max(i for i, p in enumerate(self.patterns) if p.startswith("!"))
        later = self.patterns[last_exception + 1 :]
        for pattern in ["**/.env", "**/.env.*", "**/*.dump", "**/*.sqlite3*", "frontend/build"]:
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, later)


class GitignoreTests(SimpleTestCase):
    def test_local_files(self):
        patterns = lines(ROOT / ".gitignore")
        for pattern in [".env", "*.dump", "backups/", "compose.override.yaml"]:
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)


class ComposeTests(SimpleTestCase):
    def test_required_variables_are_in_the_example(self):
        text = (ROOT / "compose.yaml").read_text()
        required = set(re.findall(r"\$\{(\w+):\?", text))
        self.assertEqual(required, {"OPENLADDER_DOMAIN", "DJANGO_SECRET_KEY", "POSTGRES_PASSWORD"})
        example = {
            line.split("=", 1)[0] for line in lines(ROOT / "deploy" / "env.example") if "=" in line
        }
        self.assertLessEqual(required | {"COMPOSE_PROJECT_NAME"}, example)

    def test_each_checkout_is_its_own_project(self):
        # Named by COMPOSE_PROJECT_NAME or the directory, and so is the image
        self.assertNotIn("name", COMPOSE)
        for name, service in SERVICES.items():
            with self.subTest(service=name):
                self.assertFalse("build" in service and "image" in service)

    def test_debug_is_off(self):
        for name in APP_SERVICES:
            with self.subTest(service=name):
                self.assertIn("build", SERVICES[name])
                self.assertEqual(SERVICES[name]["environment"]["DJANGO_DEBUG"], "false")

    def test_only_caddy_is_reachable(self):
        published = {name for name, service in SERVICES.items() if "ports" in service}
        self.assertEqual(published, {"caddy"})
        on_edge = {name for name, service in SERVICES.items() if "edge" in service["networks"]}
        self.assertEqual(on_edge, {"caddy", "web"})
        self.assertIs(COMPOSE["networks"]["backend"]["internal"], True)
        self.assertNotIn("backend", SERVICES["caddy"]["networks"])

    def test_ipv6_visitors_keep_their_address(self):
        self.assertIs(COMPOSE["networks"]["edge"]["enable_ipv6"], True)

    def test_no_service_gains_privileges(self):
        for name, service in SERVICES.items():
            with self.subTest(service=name):
                self.assertEqual(service["cap_drop"], ["ALL"])
                self.assertIn("no-new-privileges:true", service["security_opt"])
        for name in APP_SERVICES:
            with self.subTest(service=name):
                self.assertNotIn("cap_add", SERVICES[name])
                self.assertIs(SERVICES[name]["read_only"], True)

    def test_redis_is_never_required(self):
        for name in ["web", "matchmaker"]:
            with self.subTest(service=name):
                depends_on = SERVICES[name]["depends_on"]
                self.assertEqual(depends_on["redis"]["condition"], "service_started")
                self.assertEqual(depends_on["db"]["condition"], "service_healthy")
                self.assertEqual(
                    depends_on["migrate"]["condition"], "service_completed_successfully"
                )

    def test_web_trusts_only_caddy(self):
        # Safe only together with test_only_caddy_is_reachable and the Caddyfile's defaults
        self.assertEqual(SERVICES["web"]["environment"]["FORWARDED_ALLOW_IPS"], "*")

    def test_matchmaker_health(self):
        command = SERVICES["matchmaker"]["command"]
        health_file = command[command.index("--health-file") + 1]
        self.assertIn(health_file, " ".join(SERVICES["matchmaker"]["healthcheck"]["test"]))
        self.assertTrue(health_file.startswith("/tmp/"))  # the only writable place
        self.assertEqual(SERVICES["matchmaker"]["tmpfs"], ["/tmp"])


class CaddyfileTests(SimpleTestCase):
    def test_no_trusted_proxies(self):
        # Caddy then replaces any X-Forwarded-For a client sends
        self.assertNotIn("trusted_proxies", " ".join(lines(ROOT / "deploy" / "Caddyfile")))


class OwnProxyOverrideTests(SimpleTestCase):
    def setUp(self):
        self.web = OWN_PROXY["services"]["web"]
        [config] = OWN_PROXY["networks"]["edge"]["ipam"]["config"]
        self.subnet = ipaddress.ip_network(config["subnet"])

    def test_caddy_is_off(self):
        self.assertEqual(OWN_PROXY["services"]["caddy"]["profiles"], ["disabled"])

    def test_port_on_loopback_only(self):
        self.assertEqual(self.web["ports"], ["127.0.0.1:8000:8000"])

    def test_trusts_the_pinned_subnet(self):
        trusted = self.web["environment"]["FORWARDED_ALLOW_IPS"]
        self.assertNotIn("*", trusted)
        self.assertEqual(ipaddress.ip_network(trusted), self.subnet)


def client_seen_by_the_app(trusted: str, peer: str, forwarded_for: str) -> tuple[str, int] | None:
    """The client address that uvicorn hands the app, trusting `trusted`."""
    seen = {}

    async def app(scope, receive, send):
        seen["client"] = scope["client"]

    scope = {
        "type": "http",
        "scheme": "http",
        "client": (peer, 40000),
        "headers": [(b"x-forwarded-for", forwarded_for.encode())],
    }
    asyncio.run(ProxyHeadersMiddleware(app, trusted_hosts=trusted)(scope, None, None))
    return seen["client"][0]


def scheme_seen_by_the_app(trusted: str, scope_type: str, forwarded_proto: str) -> str:
    """The scheme that uvicorn hands the app for a request from Caddy, trusting `trusted`."""
    seen = {}

    async def app(scope, receive, send):
        seen["scheme"] = scope["scheme"]

    scope = {
        "type": scope_type,
        "scheme": "ws" if scope_type == "websocket" else "http",
        "client": ("172.18.0.5", 40000),
        "headers": [(b"x-forwarded-proto", forwarded_proto.encode())],
    }
    asyncio.run(ProxyHeadersMiddleware(app, trusted_hosts=trusted)(scope, None, None))
    return seen["scheme"]


class ProxyHeadersTests(SimpleTestCase):
    """What uvicorn does with each FORWARDED_ALLOW_IPS value."""

    def test_https_behind_caddy(self):
        # Django sees HTTPS, and the live-updates socket's origin check expects
        # an https:// page for a wss:// socket
        trusted = SERVICES["web"]["environment"]["FORWARDED_ALLOW_IPS"]
        self.assertEqual(scheme_seen_by_the_app(trusted, "http", "https"), "https")
        self.assertEqual(scheme_seen_by_the_app(trusted, "websocket", "https"), "wss")

    def test_behind_caddy(self):
        # Caddy sends the client's address alone, and is web's only peer
        trusted = SERVICES["web"]["environment"]["FORWARDED_ALLOW_IPS"]
        self.assertEqual(
            client_seen_by_the_app(trusted, "172.18.0.5", "203.0.113.7"), "203.0.113.7"
        )

    def test_behind_your_own_proxy(self):
        # A client's forgery, then the address the proxy appended: the proxy's wins
        trusted = OWN_PROXY["services"]["web"]["environment"]["FORWARDED_ALLOW_IPS"]
        gateway = "172.31.250.1"
        self.assertEqual(
            client_seen_by_the_app(trusted, gateway, "10.9.9.9, 203.0.113.7"), "203.0.113.7"
        )
        # From anywhere else, the header counts for nothing
        self.assertEqual(
            client_seen_by_the_app(trusted, "198.51.100.4", "203.0.113.7"), "198.51.100.4"
        )
