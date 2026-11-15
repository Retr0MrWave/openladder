from django.apps import AppConfig


class MatchmakingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "matchmaking"

    def ready(self):
        # Registers the deploy checks
        from openladder import checks  # noqa: F401
