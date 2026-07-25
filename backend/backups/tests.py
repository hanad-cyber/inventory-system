import io
import json
import tempfile
import zipfile
from pathlib import Path

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from backups.models import BackupRecord
from backups.services import create_backup, get_backup_file_path, validate_backup_package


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

    def test_admin_can_create_list_download_and_validate_backup(self):
        self.client.force_authenticate(self.admin)

        create_response = self.client.post(reverse("backups"), {"backup_type": "manual"}, format="json")
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_response.data["status"], BackupRecord.Status.COMPLETED)
        self.assertGreater(create_response.data["object_count"], 0)

        record = BackupRecord.objects.get(id=create_response.data["id"])
        backup_path = get_backup_file_path(record)
        self.assertTrue(backup_path.exists())

        with zipfile.ZipFile(backup_path, "r") as archive:
            self.assertIn("manifest.json", archive.namelist())
            self.assertIn("database.json", archive.namelist())
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["format"], "alraxma-inventory-backup")

        list_response = self.client.get(reverse("backups"))
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data[0]["id"], str(record.id))

        download_response = self.client.get(reverse("backup-download", args=[record.id]))
        self.assertEqual(download_response.status_code, status.HTTP_200_OK)
        self.assertIn("attachment", download_response["Content-Disposition"])

        with backup_path.open("rb") as handle:
            validate_response = self.client.post(
                reverse("backup-validate"),
                {"file": handle},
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

    def test_service_validation_accepts_created_backup(self):
        record = create_backup(created_by=self.admin)
        result = validate_backup_package(get_backup_file_path(record))
        self.assertTrue(result["valid"])
        self.assertEqual(result["sha256"], record.sha256)
