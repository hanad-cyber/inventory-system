from django.core.management.base import BaseCommand, CommandError

from backups.models import BackupRecord
from backups.services import create_backup


class Command(BaseCommand):
    help = "Create a database and media backup package."

    def add_arguments(self, parser):
        parser.add_argument(
            "--type",
            default=BackupRecord.BackupType.MANUAL,
            choices=[choice[0] for choice in BackupRecord.BackupType.choices],
            dest="backup_type",
        )

    def handle(self, *args, **options):
        try:
            record = create_backup(created_by=None, backup_type=options["backup_type"])
        except Exception as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Created backup {record.filename} ({record.size_bytes} bytes, sha256={record.sha256})"
            )
        )
