import io
import json
import shutil
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from backups.models import BackupRecord
from backups.services import create_backup, get_backup_file_path, get_backup_root, validate_backup_package
from backups.services import cleanup_backup_records
from inventory.models import AuditEvent


@override_settings(BACKUP_ROOT=Path(tempfile.gettempdir()) / "inventory-system-test-backups")
class BackupApiTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin",
            email="admin@example.com",
            password="pass12345",
            role=UserRole.ADMIN,
        )
        self.manager = User.objects.create_user(
            username="manager",
            email="manager@example.com",
            password="pass12345",
            role=UserRole.MANAGER,
        )

    def tearDown(self):
        shutil.rmtree(Path(settings.BACKUP_ROOT), ignore_errors=True)
        super().tearDown()

    def test_admin_can_create_list_download_and_validate_backup(self):
        self.client.force_authenticate(self.admin)

        create_response = self.client.post(reverse("backups"), {"backup_type": "manual"}, format="json")
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_response.data["status"], BackupRecord.Status.COMPLETED)
        self.assertGreater(create_response.data["object_count"], 0)

        record = BackupRecord.objects.get(id=create_response.data["id"])
        backup_path = get_backup_file_path(record)
        self.assertTrue(backup_path.exists())
        self.assertTrue(zipfile.is_zipfile(backup_path))
        self.assertIn(backup_path.read_bytes()[:4], (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"))

        with zipfile.ZipFile(backup_path, "r") as archive:
            self.assertIn("manifest.json", archive.namelist())
            self.assertIn("database.json", archive.namelist())
            self.assertIn("checksums.json", archive.namelist())
            self.assertIsNone(archive.testzip())
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["format"], "alraxma-inventory-backup")
            self.assertEqual(manifest["checksums_file"], "checksums.json")

        list_response = self.client.get(reverse("backups"))
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data[0]["id"], str(record.id))

        download_response = self.client.get(reverse("backup-download", args=[record.id]))
        self.assertEqual(download_response.status_code, status.HTTP_200_OK)
        self.assertEqual(download_response["Content-Type"], "application/zip")
        self.assertIn(f'filename="{record.filename}"', download_response["Content-Disposition"])
        self.assertEqual(download_response["X-Content-Type-Options"], "nosniff")
        downloaded_bytes = b"".join(download_response.streaming_content)
        self.assertEqual(downloaded_bytes, backup_path.read_bytes())
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(downloaded_bytes)))

        downloaded_upload = SimpleUploadedFile(record.filename, downloaded_bytes, content_type="application/zip")
        validate_response = self.client.post(
            reverse("backup-validate"),
            {"file": downloaded_upload},
            format="multipart",
        )
        self.assertEqual(validate_response.status_code, status.HTTP_200_OK)
        self.assertTrue(validate_response.data["valid"])
        self.assertEqual(validate_response.data["sha256"], record.sha256)

    def test_non_admin_cannot_access_backup_endpoints(self):
        self.client.force_authenticate(self.manager)

        response = self.client.get(reverse("backups"))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_validation_rejects_non_backup_zip(self):
        self.client.force_authenticate(self.admin)
        fake_zip = io.BytesIO()
        with zipfile.ZipFile(fake_zip, "w") as archive:
            archive.writestr("readme.txt", "not a backup")
        fake_zip.seek(0)
        fake_zip.name = "fake.zip"

        response = self.client.post(reverse("backup-validate"), {"file": fake_zip}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("incomplete", str(response.data).lower())

    def test_validation_rejects_corrupted_zip(self):
        self.client.force_authenticate(self.admin)
        corrupted = SimpleUploadedFile("corrupted.zip", b"this is not a zip archive", content_type="application/zip")

        response = self.client.post(reverse("backup-validate"), {"file": corrupted}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not a valid backup zip package", str(response.data).lower())

    def test_validation_rejects_zip_missing_manifest(self):
        self.client.force_authenticate(self.admin)
        package = io.BytesIO()
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("database.json", "[]")
            archive.writestr("checksums.json", json.dumps({"algorithm": "sha256", "files": {"database.json": "0" * 64}}))
        package.seek(0)
        package.name = "missing-manifest.zip"

        response = self.client.post(reverse("backup-validate"), {"file": package}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("missing manifest.json", str(response.data).lower())

    def test_legacy_completed_invalid_backup_cannot_be_downloaded_and_reports_the_validation_failure(self):
        self.client.force_authenticate(self.admin)
        filename = "legacy-incomplete.zip"
        package_path = get_backup_root() / filename
        with zipfile.ZipFile(package_path, "w") as archive:
            archive.writestr("database.json", "[]")
            archive.writestr("checksums.json", json.dumps({"algorithm": "sha256", "files": {}}))
        record = BackupRecord.objects.create(
            created_by=self.admin,
            status=BackupRecord.Status.COMPLETED,
            filename=filename,
            storage_path=filename,
            size_bytes=package_path.stat().st_size,
        )

        response = self.client.get(reverse("backup-download", args=[record.id]))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertIn("missing manifest.json", str(response.data).lower())
        record.refresh_from_db()
        self.assertEqual(record.status, BackupRecord.Status.FAILED)
        self.assertIn("missing manifest.json", record.error_message.lower())

    def test_failed_backup_is_not_marked_completed_or_published(self):
        with patch("backups.services._database_payload", side_effect=RuntimeError("database dump failed")):
            with self.assertRaisesRegex(RuntimeError, "database dump failed"):
                create_backup(created_by=self.admin)

        record = BackupRecord.objects.latest("created_at")
        self.assertEqual(record.status, BackupRecord.Status.FAILED)
        self.assertFalse(record.filename)
        self.assertFalse(record.storage_path)
        self.assertFalse(list(Path(settings.BACKUP_ROOT).glob("*.zip")))

    def test_service_validation_accepts_created_backup(self):
        record = create_backup(created_by=self.admin)
        result = validate_backup_package(get_backup_file_path(record))
        self.assertTrue(result["valid"])
        self.assertEqual(result["sha256"], record.sha256)

    def test_cleanup_removes_expired_files_and_records_but_preserves_newest_successful_and_running(self):
        expired = create_backup(created_by=self.admin)
        newest = create_backup(created_by=self.admin)
        running = BackupRecord.objects.create(created_by=self.admin, status=BackupRecord.Status.RUNNING)
        BackupRecord.objects.filter(id=expired.id).update(created_at=timezone.now() - timedelta(days=15))
        expired_path = get_backup_file_path(expired)

        summary = cleanup_backup_records(actor=self.admin)

        self.assertEqual(summary["deleted_records"], 1)
        self.assertFalse(expired_path.exists())
        self.assertFalse(BackupRecord.objects.filter(id=expired.id).exists())
        self.assertTrue(BackupRecord.objects.filter(id=newest.id).exists())
        self.assertTrue(BackupRecord.objects.filter(id=running.id).exists())
        self.assertTrue(AuditEvent.objects.filter(event_type="backup_cleanup").exists())

    def test_cleanup_removes_old_failed_records_and_dry_run_changes_nothing(self):
        failed = BackupRecord.objects.create(created_by=self.admin, status=BackupRecord.Status.FAILED, filename="failed.zip")
        BackupRecord.objects.filter(id=failed.id).update(created_at=timezone.now() - timedelta(days=2))

        dry_run = cleanup_backup_records(dry_run=True)
        self.assertEqual(dry_run["deleted_records"], 0)
        self.assertTrue(BackupRecord.objects.filter(id=failed.id).exists())

        summary = cleanup_backup_records()
        self.assertEqual(summary["deleted_records"], 1)
        self.assertFalse(BackupRecord.objects.filter(id=failed.id).exists())

    @override_settings(N8N_NIGHTLY_BACKUP_TOKEN="test-nightly-token")
    def test_n8n_nightly_backup_requires_token_and_returns_verified_zip(self):
        self.assertEqual(self.client.post(reverse("backup-nightly")).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(reverse("backup-nightly"), HTTP_X_N8N_BACKUP_TOKEN="wrong").status_code, status.HTTP_401_UNAUTHORIZED)

        response = self.client.post(reverse("backup-nightly"), HTTP_X_N8N_BACKUP_TOKEN="test-nightly-token")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/zip")
        self.assertIn("attachment; filename=", response["Content-Disposition"])
        package = b"".join(response.streaming_content)
        self.assertTrue(package.startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertTrue({"manifest.json", "database.json", "checksums.json"}.issubset(archive.namelist()))
        record = BackupRecord.objects.latest("created_at")
        self.assertEqual(record.backup_type, BackupRecord.BackupType.NIGHTLY)

    @override_settings(N8N_NIGHTLY_BACKUP_TOKEN="test-nightly-token")
    def test_n8n_cleanup_requires_token_returns_totals_and_respects_dry_run(self):
        expired = create_backup(created_by=self.admin)
        BackupRecord.objects.filter(id=expired.id).update(created_at=timezone.now() - timedelta(days=15))

        missing = self.client.post(reverse("backup-cleanup"))
        self.assertEqual(missing.status_code, status.HTTP_401_UNAUTHORIZED)
        dry_run = self.client.post(reverse("backup-cleanup") + "?dry_run=true", HTTP_X_N8N_BACKUP_TOKEN="test-nightly-token")
        self.assertEqual(dry_run.status_code, status.HTTP_200_OK)
        self.assertIn("deleted_records", dry_run.data)
        self.assertTrue(BackupRecord.objects.filter(id=expired.id).exists())

    @override_settings(MEDIA_ROOT=Path(tempfile.gettempdir()) / "inventory-system-test-backup-media")
    def test_backup_includes_real_media_files_with_their_bytes(self):
        media_root = Path(settings.MEDIA_ROOT)
        expected_media = {
            "users/avatar.png": b"avatar-bytes",
            "products/charger.jpg": b"charger-image-bytes",
        }
        shutil.rmtree(media_root, ignore_errors=True)
        try:
            for relative_path, content in expected_media.items():
                source_path = media_root / relative_path
                source_path.parent.mkdir(parents=True, exist_ok=True)
                source_path.write_bytes(content)

            record = create_backup(created_by=self.admin)
            with zipfile.ZipFile(get_backup_file_path(record), "r") as archive:
                media_members = [info for info in archive.infolist() if info.filename.startswith("media/") and not info.is_dir()]
                expected_archive_paths = {f"media/{relative_path}" for relative_path in expected_media}

                self.assertEqual({info.filename for info in media_members}, expected_archive_paths)
                self.assertTrue(all(info.file_size > 0 for info in media_members))
                for relative_path, content in expected_media.items():
                    self.assertEqual(archive.read(f"media/{relative_path}"), content)

                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["media_file_count"], len(media_members))
        finally:
            shutil.rmtree(media_root, ignore_errors=True)
