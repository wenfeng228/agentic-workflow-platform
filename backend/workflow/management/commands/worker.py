import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from django.core.management.base import BaseCommand
from django.db import close_old_connections, connections

from workflow.service import work_once


def tick():
    close_old_connections()
    try:
        return work_once()
    finally:
        connections.close_all()


class Command(BaseCommand):
    help = "Dispatch queued or expired tasks from the database."

    def add_arguments(self, parser):
        parser.add_argument("--concurrency", type=int, default=2, choices=range(1, 17))
        parser.add_argument("--drain", action="store_true")

    def handle(self, *args, **options):
        concurrency = options["concurrency"]
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            running = {pool.submit(tick) for _ in range(concurrency)}
            while running:
                done, running = wait(running, return_when=FIRST_COMPLETED)
                results = [job.result() for job in done]
                if not any(results):
                    if options["drain"]:
                        continue
                    time.sleep(0.4)
                while len(running) < concurrency:
                    running.add(pool.submit(tick))
