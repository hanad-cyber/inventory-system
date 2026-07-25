from collections import defaultdict
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from backups.models import BackupRecord
from backups.services import get_backup_file_path


class Command(BaseCommand):
    help = "Delete old completed backup packages beyond the configured retention windows."

    def add_arguments(self, parser):
        parser.add_argument("--daily", type=int, default=7)
        parser.add_argument("--weekly", type=int, default=4)
        parser.add_argument("--monthly", type=int, default=12)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        now = timezone.now()
        keep_ids = set()
        buckets = {
            BackupRecord.BackupType.DAILY: (options["daily"], timedelta(days=1)),
            BackupRecord.BackupType.WEEKLY: (options["weekly"], timedelta(days=7)),
            BackupRecord.BackupType.MONTHLY: (options["monthly"], timedelta(days=31)),
        }

        for backup_type, (limit, window) in buckets.items():
            records = BackupRecord.objects.filter(
                status=BackupRecord.Status.COMPLETED,
                backup_type=backup_type,
            ).order_by("-created_at")
            grouped = defaultdict(list)
            for record in records:
                age = max(now - record.created_at, timedelta())
                bucket = int(age / window)
                grouped[bucket].append(record)
            for bucket_records in grouped.values():
                keep_ids.update(record.id for record in bucket_records[:limit])

        removable = BackupRecord.objects.filter(status=BackupRecord.Status.COMPLETED).exclude(id__in=keep_ids).exclude(
            backup_type=BackupRecord.BackupType.MANUAL
        )
        removed = 0
        for record in removable:
            try:
                path = get_backup_file_path(record)
            except Exception:
                path = None
            if options["dry_run"]:
                self.stdout.write(f"Would remove {record.filename}")
                continue
            if path and path.exists():
                path.unlink()
            record.delete()
            removed += 1

        self.stdout.write(self.style.SUCCESS(f"Removed {removed} old backups."))
