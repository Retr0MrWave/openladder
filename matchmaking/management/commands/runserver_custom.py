from django.core import management
from django.core.management.base import BaseCommand, CommandError
from matchmaking.matchmaker import tick, run_continuously
import schedule


class Command(BaseCommand):
    help = 'Starts matchmaker tick schedule, then starts the server'

    def handle(self, *args, **options):
        schedule.every(2).seconds.do(tick)
        stop_run_continuously = run_continuously()

        management.call_command('runserver', '0.0.0.0:8000')

        stop_run_continuously.set()
