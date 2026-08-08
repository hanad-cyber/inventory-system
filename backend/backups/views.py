from django.conf import settings
import threading

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from accounts.permissions import RequirePermission
from backups.models import BackupRecord
from backups.serializers import BackupRecordSerializer
from backups.services import cleanup_backup_records, create_backup, get_backup_file_path, validate_backup_package
from inventory.services import log_audit


nightly_backup_lock = threading.Lock()


def _require_n8n_backup_token(request):
    expected = settings.N8N_NIGHTLY_BACKUP_TOKEN
    supplied = request.headers.get("X-N8N-Backup-Token", "")
    if not expected or not supplied or not __import__("secrets").compare_digest(supplied, expected):
        raise exceptions.AuthenticationFailed("Invalid n8n backup token.")


def _validation_error_message(exc):
    detail = exc.detail
    if isinstance(detail, dict):
        detail = detail.get("detail", detail)
    if isinstance(detail, (list, tuple)) and detail:
        detail = detail[0]
    return str(detail)


def _mark_backup_failed(record, error_message):
    record.status = BackupRecord.Status.FAILED
    record.error_message = error_message
    record.save(update_fields=["status", "error_message"])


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
        try:
            path = get_backup_file_path(record)
        except (exceptions.NotFound, exceptions.ValidationError) as exc:
            failure_reason = _validation_error_message(exc)
            _mark_backup_failed(record, failure_reason)
            raise exceptions.ValidationError({"detail": failure_reason}) from exc

        with path.open("rb") as package_handle:
            zip_signature = package_handle.read(4)
        if path.suffix.lower() != ".zip" or not zip_signature.startswith(b"PK"):
            failure_reason = "Stored backup package is not a valid ZIP archive."
            _mark_backup_failed(record, failure_reason)
            raise exceptions.ValidationError({"detail": failure_reason})
        try:
            validate_backup_package(path)
        except exceptions.ValidationError as exc:
            failure_reason = _validation_error_message(exc)
            _mark_backup_failed(record, failure_reason)
            raise exceptions.ValidationError({"detail": failure_reason}) from exc
        log_audit(
            request.user,
            "backup_downloaded",
            "BackupRecord",
            record.id,
            {"filename": record.filename, "sha256": record.sha256},
        )
        response = FileResponse(path.open("rb"), as_attachment=True, filename=record.filename, content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{record.filename}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


class BackupFailedClearView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_system"

    def delete(self, request):
        return Response(cleanup_backup_records(actor=request.user, clear_all_failed=True))


class NightlyBackupView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        _require_n8n_backup_token(request)
        if not nightly_backup_lock.acquire(blocking=False):
            return Response({"detail": "A backup is already being created."}, status=status.HTTP_409_CONFLICT)
        try:
            if BackupRecord.objects.filter(status=BackupRecord.Status.RUNNING).exists():
                return Response({"detail": "A backup is already being created."}, status=status.HTTP_409_CONFLICT)
            record = create_backup(backup_type=BackupRecord.BackupType.NIGHTLY)
            path = get_backup_file_path(record)
            validate_backup_package(path)
            response = FileResponse(path.open("rb"), as_attachment=True, filename=record.filename, content_type="application/zip")
            response["Content-Disposition"] = f'attachment; filename="{record.filename}"'
            response["X-Content-Type-Options"] = "nosniff"
            return response
        finally:
            nightly_backup_lock.release()


class BackupCleanupView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        _require_n8n_backup_token(request)
        dry_run = str(request.query_params.get("dry_run", "")).lower() in {"1", "true", "yes"}
        return Response(cleanup_backup_records(dry_run=dry_run))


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
