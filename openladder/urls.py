from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path

from matchmaking.api import api
from openladder import spa

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("matchmaking.urls")),
    path("api/v1/", api.urls),
    # Old endpoints used by the jQuery pages, to be removed with them
    path("api/", include("matchmaking.api_urls")),
]

if settings.DEBUG_TOOLBAR:
    urlpatterns.append(path("__debug__/", include("debug_toolbar.urls")))

# Last, so every other view keeps its paths: the app's routes get its fallback page
urlpatterns.append(re_path(spa.SPA_PATH, spa.spa, name="spa"))
