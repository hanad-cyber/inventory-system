from rest_framework import serializers

from backups.models import BackupRecord


class BackupRecordSerializer(serializers.ModelSerializer):
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True)

    class Meta:
        model = BackupRecord
        fields = [
            "id",
            "backup_type",
            "status",
            "filename",
            "size_bytes",
            "sha256",
            "object_count",
            "media_file_count",
            "manifest",
            "error_message",
            "created_by_email",
            "created_at",
            "completed_at",
        ]
        read_only_fields = fields
