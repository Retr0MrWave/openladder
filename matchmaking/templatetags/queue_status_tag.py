from django import template
from matchmaking.models import Ticket

register = template.Library()


@register.simple_tag
def queue_status(user):
    return Ticket.objects.filter(user=user).exists()
