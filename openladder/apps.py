from django.contrib.admin.apps import AdminConfig


class OpenLadderAdminConfig(AdminConfig):
    """`django.contrib.admin`, with a login form that shares the API login's rate limit."""

    default_site = "openladder.admin.OpenLadderAdminSite"
