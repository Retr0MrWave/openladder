"""
Extra headers for the files WhiteNoise serves (WHITENOISE_ADD_HEADERS_FUNCTION).

The settings import this module, so it must not import Django.
"""

from wsgiref.headers import Headers


def add_headers(headers: Headers, path: str, url: str) -> None:
    # Kit's version file (the app's "update available" check) and the fallback
    # page must never be cached
    if url in ("/_app/version.json", "/200.html"):
        headers["Cache-Control"] = "no-cache"
    # WhiteNoise answers before XFrameOptionsMiddleware runs, so its HTML (the
    # app's /200.html) needs the header here, or another site could frame the app
    if url.endswith(".html"):
        headers["X-Frame-Options"] = "DENY"
