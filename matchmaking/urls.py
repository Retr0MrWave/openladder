from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, re_path, include
from matchmaking import views
from django.contrib.auth import views as auth_views


urlpatterns = [
    path('', views.homepage),
    path('home/', views.homepage),
    path('accounts/', include('django.contrib.auth.urls')),
    path('logout/', auth_views.LogoutView.as_view(template_name="registration/logout.html"))
] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
