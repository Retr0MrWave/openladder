"""
ASGI config for openladder project.

It exposes the ASGI callable as a module-level variable named ``application``.
docs/deployment.md runs it with uvicorn.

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

application = get_asgi_application()
