from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, re_path, include
from django.views.generic import RedirectView
from matchmaking import views
from django.contrib.auth import views as auth_views


urlpatterns = [
    path('', views.homepage),
    path('home/', views.homepage, name='home'),
    path('accounts/', include('django.contrib.auth.urls')),
    path('accounts/register/', views.register, name='register'),
    path('accounts/profile/', RedirectView.as_view(url='/')),
    path('logout/', auth_views.LogoutView.as_view(template_name="registration/logout.html"), name='logout'),
    path('matchmaking/games/', views.list_games),
    path('matchmaking/<int:game_id>/', views.list_queues),
    path('matchmaking/<int:game_id>/<int:queue_id>/', views.queue_view),
    path('matchmaking/', RedirectView.as_view(url='/matchmaking/games/')),
    path('matchmaking/queue_status/', views.queue_status, name='status'),
    path('matchmaking/match/<int:match_id>/', views.player_list),
    path('api/mm/start_queueing/', views.start_queueing),
    path('api/mm/stop_queueing/', views.stop_queueing),
    path('api/mm/keep_alive/', views.keep_alive)
] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
