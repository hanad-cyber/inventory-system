from django.core.management.base import BaseCommand
from backups.services import cleanup_backup_records


class Command(BaseCommand):
    help = "Delete expired backup packages while preserving the newest successful backup."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        summary = cleanup_backup_records(dry_run=options["dry_run"])
        action = "Would remove" if options["dry_run"] else "Removed"
        self.stdout.write(self.style.SUCCESS(
            f"{action} {summary['deleted_records']} records, {summary['deleted_files']} files; "
            f"recovered {summary['recovered_bytes']} bytes."
        ))
