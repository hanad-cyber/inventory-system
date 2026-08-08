import hashlib
import json
import logging
import os
import uuid
import zipfile
from datetime import datetime, timedelta, timezone as dt_timezone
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
ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
SUCCESSFUL_BACKUP_RETENTION_DAYS = 14
FAILED_BACKUP_RETENTION_DAYS = 1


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


def cleanup_backup_records(*, now=None, dry_run=False, actor=None, clear_all_failed=False):
    """Safely remove expired backup records and their private package files."""
    now = now or timezone.now()
    newest_successful = BackupRecord.objects.filter(status=BackupRecord.Status.COMPLETED).order_by("-created_at").first()
    expired_successful = BackupRecord.objects.filter(
        status=BackupRecord.Status.COMPLETED,
        created_at__lt=now - timedelta(days=SUCCESSFUL_BACKUP_RETENTION_DAYS),
    )
    if newest_successful:
        expired_successful = expired_successful.exclude(id=newest_successful.id)
    failed_records = BackupRecord.objects.filter(status=BackupRecord.Status.FAILED)
    if not clear_all_failed:
        failed_records = failed_records.filter(created_at__lt=now - timedelta(days=FAILED_BACKUP_RETENTION_DAYS))

    summary = {"deleted_files": 0, "deleted_records": 0, "recovered_bytes": 0, "would_delete": [], "retained_newest_backup": str(newest_successful.id) if newest_successful else None}
    for record in list(expired_successful) + list(failed_records):
        # Running backups are never candidates; an already-open download keeps
        # its file handle, and deletion is abandoned if the filesystem rejects it.
        try:
            path = get_backup_file_path(record)
        except (exceptions.NotFound, exceptions.ValidationError):
            path = None
        size = path.stat().st_size if path and path.exists() else 0
        if dry_run:
            summary["would_delete"].append(record.filename or str(record.id))
            summary["recovered_bytes"] += size
            continue
        try:
            if path and path.exists():
                path.unlink()
                summary["deleted_files"] += 1
                summary["recovered_bytes"] += size
        except OSError:
            logger.warning("Skipped cleanup of backup currently in use: %s", record.id)
            continue
        record.delete()
        summary["deleted_records"] += 1

    # A failed creation removes its own temporary archive immediately. This
    # sweep handles only orphaned leftovers and never runs while a creation is
    # represented by a running record.
    if not BackupRecord.objects.filter(status=BackupRecord.Status.RUNNING).exists():
        for temporary_path in get_backup_root().glob(".*.partial"):
            if dry_run:
                summary["would_delete"].append(temporary_path.name)
                summary["recovered_bytes"] += temporary_path.stat().st_size
                continue
            try:
                size = temporary_path.stat().st_size
                temporary_path.unlink()
                summary["deleted_files"] += 1
                summary["recovered_bytes"] += size
            except OSError:
                logger.warning("Skipped cleanup of temporary backup in use: %s", temporary_path)

    if summary["deleted_records"] or dry_run:
        log_audit(
            actor,
            "backup_cleanup",
            "BackupRecord",
            None,
            {**summary, "dry_run": dry_run, "retention_days": SUCCESSFUL_BACKUP_RETENTION_DAYS},
        )
    return summary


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


def _file_sha256(path: Path) -> str:
    return _zip_sha256(path)


def _zip_has_valid_signature(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(4) in ZIP_SIGNATURES


def _hash_archive_member(archive: zipfile.ZipFile, name: str) -> str:
    digest = hashlib.sha256()
    with archive.open(name) as member:
        for chunk in iter(lambda: member.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(*, created_by=None, backup_type=BackupRecord.BackupType.MANUAL) -> BackupRecord:
    root = get_backup_root()
    record = BackupRecord.objects.create(created_by=created_by, backup_type=backup_type)
    timestamp = timezone.now().strftime("%Y%m%d-%H%M%S")
    filename = f"inventory-backup-{backup_type}-{timestamp}-{str(record.id)[:8]}.zip"
    relative_path = filename
    output_path = root / filename
    temporary_output_path = root / f".{filename}.{uuid.uuid4().hex}.partial"

    try:
        database_payload, object_count, model_counts = _database_payload()
        media_files = list(_iter_media_files() or [])
        database_payload_bytes = json.dumps(
            database_payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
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
            "checksums_file": "checksums.json",
        }

        checksums = {"database.json": hashlib.sha256(database_payload_bytes).hexdigest()}
        with zipfile.ZipFile(temporary_output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            archive.writestr("database.json", database_payload_bytes)
            for media_file, relative_media_path in media_files:
                archive_name = f"media/{relative_media_path}"
                checksums[archive_name] = _file_sha256(media_file)
                archive.write(media_file, archive_name)
            archive.writestr(
                "checksums.json",
                json.dumps({"algorithm": "sha256", "files": checksums}, ensure_ascii=False, indent=2),
            )

        # The final archive must be readable and internally consistent before it
        # receives its public filename or is marked as completed in the database.
        if not _zip_has_valid_signature(temporary_output_path):
            raise RuntimeError("Backup package was created without a valid ZIP signature.")
        validate_backup_package(temporary_output_path)
        os.replace(temporary_output_path, output_path)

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
        temporary_output_path.unlink(missing_ok=True)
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
            required_entries = {"manifest.json", "database.json", "checksums.json"}
            missing_entries = sorted(required_entries.difference(names))
            if missing_entries:
                raise exceptions.ValidationError(
                    {"detail": f"Backup package is incomplete: missing {', '.join(missing_entries)}."}
                )

            bad_member = archive.testzip()
            if bad_member:
                raise exceptions.ValidationError({"detail": f"Backup package has a corrupt file: {bad_member}."})

            with archive.open("manifest.json") as manifest_handle:
                manifest = json.load(manifest_handle)
            with archive.open("database.json") as database_handle:
                database_payload = json.load(database_handle)
            with archive.open("checksums.json") as checksums_handle:
                checksum_manifest = json.load(checksums_handle)

            declared_checksums = checksum_manifest.get("files") if isinstance(checksum_manifest, dict) else None
            if (
                not isinstance(checksum_manifest, dict)
                or checksum_manifest.get("algorithm") != "sha256"
                or not isinstance(declared_checksums, dict)
            ):
                raise exceptions.ValidationError({"detail": "Backup checksums are invalid."})

            protected_entries = [
                "database.json",
                *[name for name in names if name.startswith("media/") and not name.endswith("/")],
            ]
            if set(declared_checksums) != set(protected_entries):
                raise exceptions.ValidationError({"detail": "Backup checksums do not match the package contents."})
            for name in protected_entries:
                expected_checksum = declared_checksums.get(name)
                if not isinstance(expected_checksum, str) or _hash_archive_member(archive, name) != expected_checksum:
                    raise exceptions.ValidationError({"detail": f"Backup package checksum failed for {name}."})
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
