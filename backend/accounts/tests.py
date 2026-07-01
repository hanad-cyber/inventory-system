from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APITestCase
from PIL import Image

from accounts.models import User, UserRole


class AuthTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="manager@example.com",
            username="manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )

    def test_login_sets_auth_cookies(self):
        response = self.client.post(
            "/api/v1/auth/login",
            {"email": "manager@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access_token", response.cookies)
        self.assertIn("refresh_token", response.cookies)

    def test_cashier_login_requires_pin(self):
        cashier = User.objects.create_user(
            email="cashier@example.com",
            username="cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=None,
        )
        response = self.client.post(
            "/api/v1/auth/cashier-login",
            {"email": cashier.email, "password": "StrongPass123!", "pin": "1234"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_manage_users_permission_controls_user_endpoint(self):
        manager = User.objects.create_user(
            email="manager2@example.com",
            username="manager2",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        clerk = User.objects.create_user(
            email="clerk2@example.com",
            username="clerk2",
            password="StrongPass123!",
            role=UserRole.CLERK,
        )

        self.client.force_authenticate(manager)
        manager_response = self.client.get("/api/v1/users/")
        self.assertEqual(manager_response.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(clerk)
        clerk_response = self.client.get("/api/v1/users/")
        self.assertEqual(clerk_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_manager_can_update_avatar_and_delete_user(self):
        target = User.objects.create_user(
            email="target@example.com",
            username="target",
            password="StrongPass123!",
            role=UserRole.CLERK,
        )

        image_buffer = BytesIO()
        Image.new("RGB", (1, 1), color="blue").save(image_buffer, format="PNG")
        image_file = SimpleUploadedFile("avatar.png", image_buffer.getvalue(), content_type="image/png")

        self.client.force_authenticate(self.user)
        update_response = self.client.patch(
            f"/api/v1/users/{target.id}/",
            {
                "first_name": "Updated",
                "profile_image": image_file,
            },
            format="multipart",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertIn("profile_image", update_response.data)
        self.assertTrue(update_response.data["profile_image"])

        delete_response = self.client.delete(f"/api/v1/users/{target.id}/")
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)
        target.refresh_from_db()
        self.assertFalse(target.is_active)

        login_response = self.client.post(
            "/api/v1/auth/login",
            {"email": target.email, "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(login_response.status_code, status.HTTP_401_UNAUTHORIZED)
