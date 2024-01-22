from django.core import management
from django.core.management.base import BaseCommand, CommandError
from matchmaking.matchmaker import tick, run_continuously
import schedule


class Command(BaseCommand):
    help = 'Starts matchmaker tick schedule, then starts the server'

    def add_arguments(self, parser):
        parser.add_argument(
            "addrport", nargs="?", help="Optional port number, or ipaddr:port"
        )

    def handle(self, *args, **options):
        schedule.every(2).seconds.do(tick)
        stop_run_continuously = run_continuously()

        if not options["addrport"]:
            management.call_command('runserver', '0.0.0.0:8000')
        else:
            management.call_command('runserver', options["addrport"])

        stop_run_continuously.set()
