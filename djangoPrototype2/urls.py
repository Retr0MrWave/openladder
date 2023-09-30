from django.contrib import admin
from django.urls import path, include
import matchmaking

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('matchmaking.urls'))
]
