from django.contrib import admin

from backups.models import BackupRecord


@admin.register(BackupRecord)
class BackupRecordAdmin(admin.ModelAdmin):
    list_display = ("filename", "backup_type", "status", "size_bytes", "created_by", "created_at")
    list_filter = ("backup_type", "status", "created_at")
    search_fields = ("filename", "sha256", "created_by__email")
    readonly_fields = (
        "id",
        "filename",
        "storage_path",
        "size_bytes",
        "sha256",
        "object_count",
        "media_file_count",
        "manifest",
        "created_at",
        "completed_at",
    )
