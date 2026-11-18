"""
ASGI config for openladder project, served by uvicorn (docs/deployment.md).
HTTP goes to Django; WebSockets go to the live-updates socket at /ws/v1/live
(matchmaking.live).

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/asgi/
"""

import os
import warnings

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "openladder.settings")

# WhiteNoise's file responses are sync iterators, which Django buffers under
# ASGI, warning once per process. Harmless for files this small
# (https://github.com/evansd/whitenoise/issues/531)
warnings.filterwarnings(
    "ignore", message="StreamingHttpResponse must consume synchronous iterators"
)


def build_application():
    # Sets Django up, which has to come before importing anything that
    # imports models
    http_application = get_asgi_application()

    from channels.routing import ProtocolTypeRouter, URLRouter

    from matchmaking.live.auth import SessionUserMiddleware
    from matchmaking.live.routing import websocket_urlpatterns
    from matchmaking.live.security import SameOriginValidator

    return ProtocolTypeRouter(
        {
            "http": http_application,
            # The origin check comes first, so a foreign page is refused
            # before the session is even read
            "websocket": SameOriginValidator(
                SessionUserMiddleware(URLRouter(websocket_urlpatterns))
            ),
        }
    )


application = build_application()
