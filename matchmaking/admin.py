from django.contrib import admin

from .models import *

admin.site.register(Game)
admin.site.register(Rating)
admin.site.register(Queue)
admin.site.register(Match)
admin.site.register(Score)
admin.site.register(Ticket)
