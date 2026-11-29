import time
from django.core.management.base import BaseCommand, CommandError
from payroll.notification_service import process_one


class Command(BaseCommand):
    help = 'Process durable operations jobs; external providers must be configured separately.'
    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument('--once', action='store_true')
        group.add_argument('--loop', action='store_true')
    def handle(self, *args, **options):
        if options['once']:
            self.stdout.write('processed' if process_one() else 'idle')
            return
        while True:
            if not process_one():
                time.sleep(1)
