import hashlib
import json
import logging
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone as dt_timezone
from pathlib import Path, PurePosixPath

from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.core.files.uploadedfile import UploadedFile
from django.db import connection
from django.utils import timezone
from rest_framework import exceptions

from backups.models import BackupRecord
from inventory.services import log_audit

logger = logging.getLogger(__name__)

BACKUP_FORMAT_VERSION = 1
INCLUDED_APP_LABELS = {
    "accounts",
    "catalog",
    "inventory",
    "pos",
    "ai_assistant",
    "analytics_app",
    "reports",
}
ZIP_MAX_MEMBER_COUNT = 50000


def get_backup_root() -> Path:
    root = Path(settings.BACKUP_ROOT).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def get_backup_file_path(record: BackupRecord) -> Path:
    if not record.storage_path:
        raise exceptions.NotFound("Backup file is not available.")
    root = get_backup_root()
    path = (root / record.storage_path).resolve()
    if root not in path.parents and path != root:
        raise exceptions.ValidationError({"detail": "Backup path is outside the configured backup directory."})
    if not path.exists():
        raise exceptions.NotFound("Backup file no longer exists on disk.")
    return path


def _serializable_models():
    for model in apps.get_models():
        meta = model._meta
        if meta.app_label in INCLUDED_APP_LABELS and meta.managed and not meta.proxy:
            yield model


def _database_payload() -> tuple[list[dict], int, dict[str, int]]:
    payload: list[dict] = []
    counts: dict[str, int] = {}

    for model in _serializable_models():
        queryset = model._default_manager.all().order_by(model._meta.pk.name)
        model_payload = json.loads(serializers.serialize("json", queryset))
        label = model._meta.label_lower
        counts[label] = len(model_payload)
        payload.extend(model_payload)

    return payload, len(payload), counts


def _iter_media_files():
    media_root = Path(settings.MEDIA_ROOT).resolve()
    if not media_root.exists():
        return

    for path in media_root.rglob("*"):
        if path.is_file() and not path.is_symlink():
            resolved = path.resolve()
            if media_root in resolved.parents:
                yield resolved, resolved.relative_to(media_root).as_posix()


def _zip_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(*, created_by=None, backup_type=BackupRecord.BackupType.MANUAL) -> BackupRecord:
    root = get_backup_root()
    record = BackupRecord.objects.create(created_by=created_by, backup_type=backup_type)
    timestamp = timezone.now().strftime("%Y%m%d-%H%M%S")
    filename = f"inventory-backup-{backup_type}-{timestamp}-{str(record.id)[:8]}.zip"
    relative_path = filename
    output_path = root / filename

    try:
        database_payload, object_count, model_counts = _database_payload()
        media_files = list(_iter_media_files() or [])
        manifest = {
            "format": "alraxma-inventory-backup",
            "version": BACKUP_FORMAT_VERSION,
            "created_at": timezone.now().isoformat(),
            "backup_type": backup_type,
            "database_engine": connection.vendor,
            "included_apps": sorted(INCLUDED_APP_LABELS),
            "model_counts": model_counts,
            "object_count": object_count,
            "media_file_count": len(media_files),
            "restore_enabled": bool(settings.BACKUP_RESTORE_ENABLED),
            "contains_sensitive_data": True,
        }

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, suffix=".json") as db_temp:
            json.dump(database_payload, db_temp, ensure_ascii=False, separators=(",", ":"))
            database_json_path = Path(db_temp.name)

        try:
            with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                archive.write(database_json_path, "database.json")
                for media_file, relative_media_path in media_files:
                    archive.write(media_file, f"media/{relative_media_path}")
        finally:
            database_json_path.unlink(missing_ok=True)

        record.filename = filename
        record.storage_path = relative_path
        record.status = BackupRecord.Status.COMPLETED
        record.size_bytes = output_path.stat().st_size
        record.sha256 = _zip_sha256(output_path)
        record.object_count = object_count
        record.media_file_count = len(media_files)
        record.manifest = {**manifest, "sha256": record.sha256, "size_bytes": record.size_bytes}
        record.completed_at = timezone.now()
        record.save(
            update_fields=[
                "filename",
                "storage_path",
                "status",
                "size_bytes",
                "sha256",
                "object_count",
                "media_file_count",
                "manifest",
                "completed_at",
            ]
        )
        log_audit(
            created_by,
            "backup_created",
            "BackupRecord",
            record.id,
            {
                "backup_type": backup_type,
                "filename": filename,
                "size_bytes": record.size_bytes,
                "sha256": record.sha256,
            },
        )
        return record
    except Exception as exc:
        logger.exception("Backup creation failed")
        record.status = BackupRecord.Status.FAILED
        record.error_message = str(exc)
        record.completed_at = timezone.now()
        record.save(update_fields=["status", "error_message", "completed_at"])
        log_audit(created_by, "backup_failed", "BackupRecord", record.id, {"error": str(exc)})
        if output_path.exists():
            output_path.unlink()
        raise


def _hash_upload(upload: UploadedFile) -> str:
    digest = hashlib.sha256()
    upload.seek(0)
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    return digest.hexdigest()


def _unsafe_zip_name(name: str) -> bool:
    path = PurePosixPath(name)
    return path.is_absolute() or ".." in path.parts


def validate_backup_package(source) -> dict:
    source_sha256 = None
    if isinstance(source, UploadedFile):
        source_sha256 = _hash_upload(source)
        zip_source = source
    else:
        source_path = Path(source)
        source_sha256 = _zip_sha256(source_path)
        zip_source = source_path

    try:
        with zipfile.ZipFile(zip_source, "r") as archive:
            names = archive.namelist()
            if len(names) > ZIP_MAX_MEMBER_COUNT:
                raise exceptions.ValidationError({"detail": "Backup package has too many files."})
            if any(_unsafe_zip_name(name) for name in names):
                raise exceptions.ValidationError({"detail": "Backup package contains unsafe file paths."})
            if "manifest.json" not in names or "database.json" not in names:
                raise exceptions.ValidationError({"detail": "Backup package must include manifest.json and database.json."})

            bad_member = archive.testzip()
            if bad_member:
                raise exceptions.ValidationError({"detail": f"Backup package has a corrupt file: {bad_member}."})

            with archive.open("manifest.json") as manifest_handle:
                manifest = json.load(manifest_handle)
            with archive.open("database.json") as database_handle:
                database_payload = json.load(database_handle)
    except zipfile.BadZipFile as exc:
        raise exceptions.ValidationError({"detail": "Uploaded file is not a valid backup zip package."}) from exc
    finally:
        if isinstance(source, UploadedFile):
            source.seek(0)

    if manifest.get("format") != "alraxma-inventory-backup":
        raise exceptions.ValidationError({"detail": "Backup manifest is not for this inventory system."})
    if manifest.get("version") != BACKUP_FORMAT_VERSION:
        raise exceptions.ValidationError({"detail": "Backup format version is not supported."})
    if not isinstance(database_payload, list):
        raise exceptions.ValidationError({"detail": "Backup database payload is invalid."})

    media_count = sum(1 for name in names if name.startswith("media/") and not name.endswith("/"))
    return {
        "valid": True,
        "sha256": source_sha256,
        "created_at": manifest.get("created_at"),
        "backup_type": manifest.get("backup_type"),
        "database_engine": manifest.get("database_engine"),
        "object_count": len(database_payload),
        "media_file_count": media_count,
        "included_apps": manifest.get("included_apps", []),
        "restore_enabled": bool(settings.BACKUP_RESTORE_ENABLED),
        "checked_at": datetime.now(dt_timezone.utc).isoformat(),
    }
