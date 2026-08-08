import uuid

from django.conf import settings
from django.db import models


class BackupRecord(models.Model):
    class BackupType(models.TextChoices):
        MANUAL = "manual", "Manual"
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        PRE_RESTORE = "pre_restore", "Pre-Restore"
        NIGHTLY = "nightly", "Nightly"

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    backup_type = models.CharField(max_length=24, choices=BackupType.choices, default=BackupType.MANUAL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RUNNING)
    filename = models.CharField(max_length=255, blank=True)
    storage_path = models.CharField(max_length=500, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    object_count = models.PositiveIntegerField(default=0)
    media_file_count = models.PositiveIntegerField(default=0)
    manifest = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="backup_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"], name="backups_bac_status_08f276_idx"),
            models.Index(fields=["backup_type", "created_at"], name="backups_bac_backup__fc0cb9_idx"),
        ]

    def __str__(self):
        return self.filename or str(self.id)
