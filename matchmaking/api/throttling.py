"""
Rate limits per client address, for the endpoints that check passwords:
logging in and registering.

Ninja's own throttles don't fit. `AnonRateThrottle` skips every request whose
`request.auth` is set, and `csrf_auth` sets it on these endpoints, so it would
never limit them; and `SimpleRateThrottle` keeps each request's state on the
instance, which every request to the endpoint shares, also concurrently.

Ninja runs throttles after authentication, which here is the CSRF check, so a
request without a token gets 403 and doesn't count. A throttled request gets
429 `too_many_requests` with a `Retry-After` header.
"""

import ipaddress
import logging
import re
import time

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest
from ninja.throttling import BaseThrottle

logger = logging.getLogger(__name__)

# N/unit, where the unit may have a number in front: 5/10minutes is 5 per 10
# minutes. Ninja's and DRF's short units work too, so 30/min and 30/m mean 30/minute
RATE = re.compile(r"(?P<limit>\d+)/(?P<count>[1-9]\d*)?(?P<unit>[a-z]+)")
UNITS = {
    **dict.fromkeys(["s", "sec", "second", "seconds"], 1),
    **dict.fromkeys(["m", "min", "minute", "minutes"], 60),
    **dict.fromkeys(["h", "hour", "hours"], 60 * 60),
    **dict.fromkeys(["d", "day", "days"], 24 * 60 * 60),
}

# How many addresses one IPv6 client counts as: a /64 is the smallest network
# that providers hand out, so a client can change addresses within it at will
IPV6_PREFIX = 64


def parse_rate(rate: str) -> tuple[int, int]:
    """`"30/minute"` as (30, 60): the requests allowed per window, and the window's seconds."""
    match = RATE.fullmatch(rate.strip().lower())
    if match is None or match["unit"] not in UNITS:
        raise ValueError(f"{rate!r} isn't a rate such as 30/minute")
    return int(match["limit"]), int(match["count"] or 1) * UNITS[match["unit"]]


def client_ip(request: HttpRequest) -> str:
    """
    The client's address, from REMOTE_ADDR, which uvicorn sets from a trusted
    proxy's X-Forwarded-For. An IPv6 client counts as its /64.

    Only as good as the proxy chain: when a proxy in front isn't set up as
    docs/deployment.md describes, every client looks like the same address.
    """
    remote_addr = request.META.get("REMOTE_ADDR") or ""
    try:
        address = ipaddress.ip_address(remote_addr)
    except ValueError:
        # Not an IP address, e.g. a Unix socket's: all such clients share one count
        return "unknown"
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            # An IPv4 client of a dual-stack socket
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, IPV6_PREFIX), strict=False))
    return str(address)


_last_warning = float("-inf")


def warn_once_a_minute(message: str, **kwargs) -> None:
    """Log a WARNING at most once a minute per process, so that an outage doesn't flood the logs."""
    global _last_warning
    if (now := time.monotonic()) - _last_warning >= 60:
        _last_warning = now
        logger.warning(message, **kwargs)


class FixedWindowThrottle(BaseThrottle):
    """
    At most N requests per window from one client address, with the rate
    `settings.THROTTLE_RATES[scope]`, such as "30/minute". Windows are fixed
    (each minute of the clock, for a per-minute rate), so a client can make up
    to twice the limit across the turn of a window.

    Counted in the default cache with add() and incr(), which are atomic on
    Redis and on LocMemCache. Holds no state of its own, so one instance can
    serve concurrent requests.

    If the cache fails (Redis is down), requests are let through: an outage of
    Redis must not stop people signing in. So are they if the rate is invalid,
    which `manage.py check` reports (openladder.E003) before the app starts.
    """

    def __init__(self, scope: str):
        self.scope = scope

    def rate(self) -> tuple[int, int]:
        # Read for each request, so a test can change it
        return parse_rate(settings.THROTTLE_RATES[self.scope])

    def allow_request(self, request: HttpRequest) -> bool:
        try:
            limit, window = self.rate()
        except ValueError:
            warn_once_a_minute(
                f"Rate limits are off: THROTTLE_RATES[{self.scope!r}] is invalid "
                "(manage.py check).",
                exc_info=True,
            )
            return True
        key = f"throttle:{self.scope}:{int(time.time()) // window}:{client_ip(request)}"
        try:
            # The key lives a little longer than its window, which its name ends
            cache.add(key, 0, timeout=window + 1)
            return cache.incr(key) <= limit
        except ValueError:
            # The key expired between add() and incr(): its window is over
            return True
        except Exception:
            warn_once_a_minute(
                "Rate limits are off: the cache is unavailable. Logins and registrations "
                "aren't limited until it is back.",
                exc_info=True,
            )
            return True

    def wait(self) -> float:
        """Seconds until the current window ends."""
        _, window = self.rate()
        return window - time.time() % window
