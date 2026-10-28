from django.test import TestCase
from django.utils import timezone

from matchmaking.api.testing import make_queue, make_user
from matchmaking.models import Ticket


class TicketTests(TestCase):
    def test_default_timestamps_are_aware(self):
        before = timezone.now()
        ticket = Ticket.objects.create(user=make_user("alice"), queue=make_queue())
        after = timezone.now()

        for field in ("timestamp", "upd_timestamp"):
            with self.subTest(field=field):
                value = getattr(ticket, field)
                self.assertTrue(timezone.is_aware(value), f"{field} is naive: {value!r}")
                self.assertLessEqual(before, value)
                self.assertLessEqual(value, after)
