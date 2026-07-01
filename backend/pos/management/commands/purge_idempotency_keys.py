"""
Management command to purge expired idempotency keys.

Run this daily via cron or Celery beat to prevent the IdempotencyKey table
from growing indefinitely:

    python manage.py purge_idempotency_keys --hours 24

Default TTL: 24 hours.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from pos.models import IdempotencyKey


class Command(BaseCommand):
    help = "Delete expired idempotency keys older than a given threshold."

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours",
            type=int,
            default=24,
            help="Delete keys older than this many hours (default: 24).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report how many keys would be deleted without actually deleting.",
        )

    def handle(self, *args, **options):
        hours = options["hours"]
        dry_run = options["dry_run"]
        cutoff = timezone.now() - timedelta(hours=hours)

        queryset = IdempotencyKey.objects.filter(created_at__lt=cutoff)
        count = queryset.count()

        if dry_run:
            self.stdout.write(self.style.WARNING(f"[DRY RUN] Would delete {count} idempotency keys older than {hours}h."))
            return

        deleted, _ = queryset.delete()
        self.stdout.write(self.style.SUCCESS(f"Purged {deleted} expired idempotency keys (older than {hours}h)."))
