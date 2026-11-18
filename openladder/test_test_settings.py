"""
The test session's own settings (the root conftest.py), whatever `.env` or the
environment says. CI sets REDIS_URL to a port where nothing listens, so a test
that still reached Redis would fail there.
"""

from channels.layers import get_channel_layer
from django.conf import settings
from django.core.cache import cache, caches
from django.core.cache.backends.locmem import LocMemCache
from django.test import SimpleTestCase


class TestSettingsTests(SimpleTestCase):
    def test_never_a_real_cache(self):
        self.assertIsInstance(caches["default"], LocMemCache)
        self.assertEqual(
            settings.CACHES,
            {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
        )

    def test_plain_http(self):
        self.assertFalse(settings.SECURE_SSL_REDIRECT)

    def test_live_updates_are_off(self):
        # Their own tests turn on an in-memory channel layer
        self.assertEqual(settings.CHANNEL_LAYERS, {})
        self.assertIsNone(get_channel_layer())

    def test_each_test_starts_with_an_empty_cache(self):
        # Together with the next test: whichever runs second finds nothing
        self.assertIsNone(cache.get("test-settings-marker"))
        cache.set("test-settings-marker", 1)

    def test_each_test_starts_with_an_empty_cache_again(self):
        self.assertIsNone(cache.get("test-settings-marker"))
        cache.set("test-settings-marker", 1)
