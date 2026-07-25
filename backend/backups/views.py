from django.conf import settings
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import RequirePermission
from backups.models import BackupRecord
from backups.serializers import BackupRecordSerializer
from backups.services import create_backup, get_backup_file_path, validate_backup_package
from inventory.services import log_audit


class BackupPolicyView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_system"

    def get(self, request):
        latest = BackupRecord.objects.filter(status=BackupRecord.Status.COMPLETED).first()
        return Response(
            {
                "create_enabled": True,
                "restore_enabled": bool(settings.BACKUP_RESTORE_ENABLED),
                "encryption": "storage-protected",
                "retention": {
                    "daily": settings.BACKUP_RETENTION_DAILY,
                    "weekly": settings.BACKUP_RETENTION_WEEKLY,
                    "monthly": settings.BACKUP_RETENTION_MONTHLY,
                },
                "latest_backup_at": latest.created_at.isoformat() if latest else None,
                "latest_backup_id": str(latest.id) if latest else None,
                "private_storage": True,
            }
        )


class BackupListCreateView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_system"

    def get(self, request):
        records = BackupRecord.objects.select_related("created_by").all()[:50]
        return Response(BackupRecordSerializer(records, many=True).data)

    def post(self, request):
        backup_type = request.data.get("backup_type") or BackupRecord.BackupType.MANUAL
        valid_types = {choice[0] for choice in BackupRecord.BackupType.choices}
        if backup_type not in valid_types:
            return Response({"detail": "Invalid backup type."}, status=status.HTTP_400_BAD_REQUEST)
        record = create_backup(created_by=request.user, backup_type=backup_type)
        return Response(BackupRecordSerializer(record).data, status=status.HTTP_201_CREATED)


class BackupDownloadView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_system"

    def get(self, request, backup_id):
        record = get_object_or_404(BackupRecord, id=backup_id, status=BackupRecord.Status.COMPLETED)
        path = get_backup_file_path(record)
        log_audit(
            request.user,
            "backup_downloaded",
            "BackupRecord",
            record.id,
            {"filename": record.filename, "sha256": record.sha256},
        )
        return FileResponse(path.open("rb"), as_attachment=True, filename=record.filename)


class BackupValidateView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_system"
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            return Response({"detail": "Upload a backup zip file."}, status=status.HTTP_400_BAD_REQUEST)
        result = validate_backup_package(upload)
        log_audit(
            request.user,
            "backup_validated",
            "BackupRecord",
            None,
            {"filename": upload.name, "sha256": result["sha256"], "object_count": result["object_count"]},
        )
        return Response(result)
