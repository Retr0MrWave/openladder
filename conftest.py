import pytest
from django.core.cache import cache, caches
from django.core.cache.backends.locmem import LocMemCache
from django.test import override_settings

# The test session's own settings, whatever .env says. No HTTPS redirect: with
# DEBUG off (as in CI) the settings redirect every plain-HTTP request to HTTPS,
# and the test client speaks plain HTTP. And never the developer's Redis: its
# clear() empties the whole Redis database, whatever the key prefix. Live
# updates are off: their tests turn on an in-memory channel layer.
TEST_SETTINGS = override_settings(
    SECURE_SSL_REDIRECT=False,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CHANNEL_LAYERS={},
)


@pytest.fixture(autouse=True, scope="session")
def _test_settings():
    with TEST_SETTINGS:
        yield


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    # Each test starts with no requests counted. Only ever a LocMem cache, so
    # this can never empty a real server's
    assert isinstance(caches["default"], LocMemCache)
    cache.clear()
    yield
