from django.apps import AppConfig


class MatchmakingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "matchmaking"

    def ready(self):
        # Registers the deploy checks, and the receiver that closes a session's
        # live-updates sockets when it logs out
        from matchmaking.live import signals  # noqa: F401
        from openladder import checks  # noqa: F401
