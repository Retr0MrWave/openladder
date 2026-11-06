"""
The matchmaker process: it starts matches and expires abandoned tickets every
few seconds, until it gets SIGINT or SIGTERM. Run exactly one, alongside the
web server.

A tick that fails is logged, and the next one runs as usual. After
`MAX_FAILED_TICKS` in a row the command exits with an error, so that a process
manager restarts it. Stopping waits for the current tick, but a tick is safe
to kill: each match starts in one transaction.
"""

import argparse
import logging
import math
import signal
from pathlib import Path
from queue import Empty, SimpleQueue

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from matchmaking.matchmaker import expire_tickets, tick

logger = logging.getLogger(__name__)

DEFAULT_INTERVAL = 2.0
# A minute at the default interval, which lets a database restart pass quietly
MAX_FAILED_TICKS = 30


def positive_seconds(value: str) -> float:
    """Parse `--interval`."""
    seconds = float(value)
    if not 0 < seconds < math.inf:
        raise argparse.ArgumentTypeError(f"{value} isn't a positive number of seconds")
    return seconds


class Command(BaseCommand):
    help = "Runs the matchmaker until it gets SIGINT or SIGTERM. Run exactly one."

    def add_arguments(self, parser):
        parser.add_argument(
            "--interval",
            type=positive_seconds,
            default=DEFAULT_INTERVAL,
            metavar="SECONDS",
            help="pause between ticks (default: %(default)s)",
        )
        parser.add_argument(
            "--health-file",
            type=Path,
            metavar="PATH",
            help="touch this file after every tick, failed or not, for a healthcheck to watch",
        )

    def handle(self, *args, interval, health_file, **options):
        # Not an Event: a signal handler can interrupt Event.wait() while it
        # holds the Event's lock, and Event.set() would then wait for that
        # lock for ever. SimpleQueue.put() is safe to call at any moment.
        stop = SimpleQueue()

        def request_stop(signum, frame):
            stop.put(signum)

        # Never restored: one stop can arrive twice, because `uv run` passes on
        # a signal that a process manager also sent to its process group, and
        # the second one would kill the process on its way out
        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, request_stop)

        self.report(f"Matchmaker started: a tick every {interval} seconds")
        self.run_ticks(stop, interval, health_file)
        self.report("Matchmaker stopped")

    def report(self, message: str) -> None:
        self.stdout.write(message)
        # In a pipe, like under a process manager, it would wait for the buffer to fill
        self.stdout.flush()

    def run_ticks(self, stop: SimpleQueue, interval: float, health_file: Path | None) -> None:
        """Run a tick every `interval` seconds until `stop` gets an item."""
        failed_ticks = 0
        while True:
            failed_ticks = 0 if self.run_tick() else failed_ticks + 1
            if health_file is not None:
                health_file.touch()
            if failed_ticks >= MAX_FAILED_TICKS:
                raise CommandError(f"Exiting after {failed_ticks} failed ticks in a row")
            try:
                stop.get(timeout=interval)
            except Empty:
                continue
            return

    def run_tick(self) -> bool:
        """
        Run one tick and return whether it worked. A queue that fails on its
        own doesn't fail the tick: `tick()` logs and skips it, and a restart
        wouldn't help.
        """
        try:
            # What Django does around a request: the loop outlives connections
            # that broke or reached their maximum age
            close_old_connections()
            for match in tick():
                self.report(f"Started match {match.pk}")
            expire_tickets()
        except Exception:
            logger.exception("Matchmaker tick failed")
            return False
        return True
