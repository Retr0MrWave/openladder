from django.urls import path, re_path

from matchmaking.live.consumers import LiveConsumer, not_found

websocket_urlpatterns = [
    path("ws/v1/live", LiveConsumer.as_asgi()),
    # Last: a clean 4404 instead of Channels' "No route found" error
    re_path(r"", not_found),
]
