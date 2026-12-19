import json

from django.core.management.base import BaseCommand

from workflow.api import api


class Command(BaseCommand):
    help = "Write the public API contract to stdout."

    def handle(self, **options):
        self.stdout.write(json.dumps(api.get_openapi_schema(), sort_keys=True))
