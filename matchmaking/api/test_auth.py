from http import HTTPStatus

from django.contrib.auth import get_user_model
from django.test import TestCase

User = get_user_model()


class MeTests(TestCase):
    def test_logged_in(self):
        user = User.objects.create_user(username="testuser", password="Test-password-1")
        self.client.force_login(user)
        response = self.client.get("/api/v1/me")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), {"id": user.id, "username": "testuser"})

    def test_anonymous(self):
        response = self.client.get("/api/v1/me")
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), {"code": "unauthorized", "detail": "Unauthorized"})
