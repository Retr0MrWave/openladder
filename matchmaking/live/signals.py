"""
Logging out closes the sockets opened with that session at once, on every
app server process. matchmaking's AppConfig.ready() imports this module.
"""

from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from matchmaking.live.publish import notify_session_ended


@receiver(user_logged_out, dispatch_uid="matchmaking.live.close_sockets")
def close_sockets(sender, request, user, **kwargs):
    # Sent before the session is flushed, so its key is still the old one
    session_key = request.session.session_key if request is not None else None
    if user is not None and session_key:
        notify_session_ended(user.pk, session_key)
