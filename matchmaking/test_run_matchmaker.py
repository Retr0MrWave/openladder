import signal
import tempfile
import threading
import time
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError
from django.test import TestCase
from django.utils import timezone

from matchmaking.api.testing import make_queue, make_user
from matchmaking.management.commands import run_matchmaker
from matchmaking.management.commands.run_matchmaker import MAX_FAILED_TICKS
from matchmaking.matchmaker import TICKET_EXPIRY, tick
from matchmaking.models import Match, Ticket


def send_signal(signum: int = signal.SIGTERM) -> None:
    """Signal the main thread, which runs the command, like a process manager would."""
    signal.pthread_kill(threading.main_thread().ident, signum)


def ticks_then_stop(*results):
    """
    A `tick()` that goes through `results`, each one what a tick returns or an
    exception for it to raise, and sends a stop signal during the last one.
    """
    remaining = list(results)

    def fake_tick():
        result = remaining.pop(0)
        if not remaining:
            send_signal()
        if isinstance(result, Exception):
            raise result
        return result

    return fake_tick


class RunMatchmakerTests(TestCase):
    def setUp(self):
        # It would close the connection that holds the test's transaction
        patcher = mock.patch.object(run_matchmaker, "close_old_connections")
        self.close_old_connections = patcher.start()
        self.addCleanup(patcher.stop)
        # The command keeps its signal handlers; don't leave them to pytest
        for signum in (signal.SIGINT, signal.SIGTERM):
            self.addCleanup(signal.signal, signum, signal.getsignal(signum))

    def run_command(self, interval: float = 0.001, **options) -> str:
        out = StringIO()
        call_command("run_matchmaker", interval=interval, stdout=out, **options)
        return out.getvalue()

    def patch_tick(self, fake_tick):
        return mock.patch.object(run_matchmaker, "tick", side_effect=fake_tick)

    def test_tick_starts_a_match(self):
        queue = make_queue()
        for name in ("alice", "bob"):
            Ticket.objects.create(user=make_user(name), queue=queue)

        def tick_and_stop():
            send_signal()
            return tick()

        with self.patch_tick(tick_and_stop):
            output = self.run_command()

        match = Match.objects.get()
        self.assertFalse(Ticket.objects.exists())
        self.assertIn(f"Started match {match.pk}", output)
        self.close_old_connections.assert_called_once_with()

    def test_expires_abandoned_tickets(self):
        Ticket.objects.create(
            user=make_user("alice"),
            queue=make_queue(),
            upd_timestamp=timezone.now() - TICKET_EXPIRY - timedelta(seconds=1),
        )

        with self.patch_tick(ticks_then_stop([])):
            self.run_command()

        self.assertFalse(Ticket.objects.exists())

    def test_signal_during_a_tick_stops_after_it(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            finished = []

            def slow_tick(signum=signum, finished=finished):
                send_signal(signum)
                finished.append(True)
                return []

            with self.subTest(signum=signum), self.patch_tick(slow_tick) as fake_tick:
                output = self.run_command(interval=60)

                fake_tick.assert_called_once_with()
                self.assertEqual(finished, [True])
                self.assertIn("Matchmaker stopped", output)

    def test_signal_between_ticks_stops_without_waiting_for_the_next(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            timer = threading.Timer(0.01, send_signal, [signum])

            def tick_then_wait_for_signal(timer=timer):
                # From here on, the command's signal handlers are in place
                timer.start()
                return []

            with self.subTest(signum=signum), self.patch_tick(tick_then_wait_for_signal) as fake:
                started = time.monotonic()
                self.run_command(interval=60)

                self.assertLess(time.monotonic() - started, 30)
                fake.assert_called_once_with()
            timer.join()

    def test_late_signal_doesnt_kill_it_on_the_way_out(self):
        # One stop can arrive twice: `uv run` passes on a signal that a process
        # manager also sent to its whole process group
        default = signal.getsignal(signal.SIGTERM)

        with self.patch_tick(ticks_then_stop([])):
            self.run_command()

        self.assertNotEqual(signal.getsignal(signal.SIGTERM), default)
        send_signal()

    def test_failed_tick_doesnt_stop_the_next_ones(self):
        error = DatabaseError("database is locked")

        with (
            self.patch_tick(ticks_then_stop(error, [])) as fake_tick,
            self.assertLogs(run_matchmaker.logger, "ERROR") as logs,
        ):
            output = self.run_command()

        self.assertEqual(fake_tick.call_count, 2)
        [record] = logs.records
        self.assertIs(record.exc_info[1], error)
        self.assertIn("Matchmaker stopped", output)
        # Every tick starts without the connection that may have caused the last failure
        self.assertEqual(self.close_old_connections.call_count, 2)

    def test_failed_expiry_doesnt_stop_the_next_ticks(self):
        error = DatabaseError("database is locked")

        with (
            self.patch_tick(ticks_then_stop([], [])) as fake_tick,
            mock.patch.object(run_matchmaker, "expire_tickets", side_effect=[error, []]),
            self.assertLogs(run_matchmaker.logger, "ERROR") as logs,
        ):
            self.run_command()

        self.assertEqual(fake_tick.call_count, 2)
        [record] = logs.records
        self.assertIs(record.exc_info[1], error)

    def test_exits_after_too_many_failed_ticks_in_a_row(self):
        with (
            self.patch_tick(DatabaseError("database is locked")) as fake_tick,
            self.assertLogs(run_matchmaker.logger, "ERROR"),
            self.assertRaises(CommandError) as raised,
        ):
            self.run_command()

        self.assertEqual(fake_tick.call_count, MAX_FAILED_TICKS)
        self.assertEqual(raised.exception.returncode, 1)

    def test_good_tick_resets_the_failure_count(self):
        almost_too_many = [DatabaseError("database is locked")] * (MAX_FAILED_TICKS - 1)

        with (
            self.patch_tick(ticks_then_stop(*almost_too_many, [], *almost_too_many, [])) as fake,
            self.assertLogs(run_matchmaker.logger, "ERROR"),
        ):
            output = self.run_command()

        self.assertEqual(fake.call_count, 2 * MAX_FAILED_TICKS)
        self.assertIn("Matchmaker stopped", output)

    def test_touches_the_health_file_after_every_tick_failed_or_not(self):
        scripted_tick = ticks_then_stop(DatabaseError("database is locked"), [], [])
        touched_before_tick = []

        with tempfile.TemporaryDirectory() as directory:
            health_file = Path(directory) / "alive"

            def fake_tick():
                touched_before_tick.append(health_file.exists())
                health_file.unlink(missing_ok=True)
                return scripted_tick()

            with self.patch_tick(fake_tick), self.assertLogs(run_matchmaker.logger, "ERROR"):
                self.run_command(health_file=health_file)

            self.assertEqual(touched_before_tick, [False, True, True])
            self.assertTrue(health_file.exists())

    def test_interval_in_seconds(self):
        self.assertEqual(run_matchmaker.positive_seconds("0.5"), 0.5)

    def test_interval_must_be_a_positive_number_of_seconds(self):
        for interval in ("0", "-1", "nan", "inf", "soon"):
            with self.subTest(interval=interval), self.assertRaises(CommandError):
                call_command("run_matchmaker", f"--interval={interval}")
