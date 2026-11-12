import pytest
from django.test import override_settings


@pytest.fixture(autouse=True, scope="session")
def _plain_http():
    # With DEBUG off (as in CI), the settings redirect every plain-HTTP request
    # to HTTPS, and the test client speaks plain HTTP
    with override_settings(SECURE_SSL_REDIRECT=False):
        yield
