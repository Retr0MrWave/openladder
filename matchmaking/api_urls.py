from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, re_path, include
from django.views.generic import RedirectView
from matchmaking import views, api_views
from django.contrib.auth import views as auth_views

urlpatterns = [
    path('mm/start_queueing/', api_views.start_queueing),
    path('mm/stop_queueing/', api_views.stop_queueing),
    path('mm/keep_alive/', api_views.keep_alive),
    path('mm/get_queue_data/', api_views.api_get_queue_data),
    path('mm/get_match_users/', api_views.get_match_users),
    path('mm/get_match_data/', api_views.get_match_data),
    path('mm/get_rating_data/', api_views.get_rating_data),
    path('mm/get_match_history/', api_views.get_match_history),
    path('stats/get_user_stats/', api_views.get_user_stats),
    path('stats/get_game_stats/', api_views.get_game_stats),

    path('mm/set_match_team_name/', api_views.set_match_team_name),
    path('mm/set_match_score/', api_views.set_match_score),
    path('mm/set_score_confirmed/', api_views.set_score_confirmed)
] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

