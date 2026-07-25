from io import BytesIO

from django.contrib.auth.hashers import make_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase
from PIL import Image

from accounts.models import PosSession, User, UserRole
from accounts.pin_security import verify_manager_approval_pin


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

    def test_normal_login_cannot_unlock_a_cashier_terminal(self):
        cashier = User.objects.create_user(
            email="normal-login-cashier@example.com",
            username="normal-login-cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("1234"),
        )

        response = self.client.post(
            "/api/v1/auth/login",
            {"email": cashier.email, "password": "StrongPass123!"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["detail"], "Cashiers must use cashier terminal login with their PIN.")

    def test_cashier_login_creates_a_separate_pos_session_cookie(self):
        cashier = User.objects.create_user(
            email="terminal-cashier@example.com",
            username="terminal-cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("1234"),
        )

        response = self.client.post(
            "/api/v1/auth/cashier-login",
            {"email": cashier.email, "password": "StrongPass123!", "pin": "1234"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access_token", response.cookies)
        self.assertIn("pos_session", response.cookies)

    def test_pos_lock_revokes_the_current_terminal_session(self):
        cashier = User.objects.create_user(
            email="lock-cashier@example.com",
            username="lock-cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("1234"),
        )

        login_response = self.client.post(
            "/api/v1/auth/cashier-login",
            {"email": cashier.email, "password": "StrongPass123!", "pin": "1234"},
            format="json",
        )
        self.assertEqual(login_response.status_code, status.HTTP_200_OK)
        self.assertEqual(PosSession.objects.filter(user=cashier, revoked_at__isnull=True).count(), 1)

        lock_response = self.client.post("/api/v1/auth/pos/lock", {}, format="json")
        self.assertEqual(lock_response.status_code, status.HTTP_200_OK)
        self.assertEqual(PosSession.objects.filter(user=cashier, revoked_at__isnull=True).count(), 0)

    @override_settings(PIN_FAILURE_LIMIT=5, PIN_LOCKOUT_SECONDS=900)
    def test_cashier_pin_locks_the_account_after_five_failures_across_ips(self):
        cashier = User.objects.create_user(
            email="cashier-lockout@example.com",
            username="cashier-lockout",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("1234"),
        )
        payload = {"email": cashier.email, "password": "StrongPass123!", "pin": "0000"}

        for attempt in range(1, 6):
            response = self.client.post(
                "/api/v1/auth/cashier-login",
                payload,
                format="json",
                REMOTE_ADDR=f"203.0.113.{attempt}",
            )
            expected_status = status.HTTP_429_TOO_MANY_REQUESTS if attempt == 5 else status.HTTP_401_UNAUTHORIZED
            self.assertEqual(response.status_code, expected_status)

        cashier.refresh_from_db()
        self.assertEqual(cashier.cashier_pin_failed_attempts, 5)
        self.assertIsNotNone(cashier.cashier_pin_locked_until)

        locked_response = self.client.post(
            "/api/v1/auth/cashier-login",
            {"email": cashier.email, "password": "StrongPass123!", "pin": "1234"},
            format="json",
            REMOTE_ADDR="203.0.113.99",
        )
        self.assertEqual(locked_response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @override_settings(PIN_FAILURE_LIMIT=5, PIN_LOCKOUT_SECONDS=900)
    def test_successful_cashier_pin_clears_prior_failures(self):
        cashier = User.objects.create_user(
            email="cashier-pin-reset@example.com",
            username="cashier-pin-reset",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("1234"),
        )

        for attempt in range(1, 3):
            response = self.client.post(
                "/api/v1/auth/cashier-login",
                {"email": cashier.email, "password": "StrongPass123!", "pin": "0000"},
                format="json",
                REMOTE_ADDR=f"198.51.100.{attempt}",
            )
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        cashier.refresh_from_db()
        self.assertEqual(cashier.cashier_pin_failed_attempts, 2)

        response = self.client.post(
            "/api/v1/auth/cashier-login",
            {"email": cashier.email, "password": "StrongPass123!", "pin": "1234"},
            format="json",
            REMOTE_ADDR="198.51.100.99",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        cashier.refresh_from_db()
        self.assertEqual(cashier.cashier_pin_failed_attempts, 0)
        self.assertIsNone(cashier.cashier_pin_locked_until)

    @override_settings(PIN_FAILURE_LIMIT=2, PIN_LOCKOUT_SECONDS=900)
    def test_changing_cashier_or_manager_pin_clears_its_lockout(self):
        cashier = User.objects.create_user(
            email="cashier-pin-change@example.com",
            username="cashier-pin-change",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("1234"),
        )
        for attempt in range(1, 3):
            self.client.post(
                "/api/v1/auth/cashier-login",
                {"email": cashier.email, "password": "StrongPass123!", "pin": "0000"},
                format="json",
                REMOTE_ADDR=f"192.0.2.{attempt}",
            )

        cashier.refresh_from_db()
        self.assertIsNotNone(cashier.cashier_pin_locked_until)
        cashier.cashier_pin_hash = make_password("5678")
        cashier.save(update_fields=["cashier_pin_hash"])
        cashier.refresh_from_db()
        self.assertEqual(cashier.cashier_pin_failed_attempts, 0)
        self.assertIsNone(cashier.cashier_pin_locked_until)

        manager = User.objects.create_user(
            email="manager-pin-change@example.com",
            username="manager-pin-change",
            password="StrongPass123!",
            role=UserRole.MANAGER,
            approval_pin_hash=make_password("1234"),
        )
        self.assertFalse(verify_manager_approval_pin(manager, "0000").valid)
        self.assertFalse(verify_manager_approval_pin(manager, "0000").valid)
        manager.refresh_from_db()
        self.assertIsNotNone(manager.approval_pin_locked_until)

        manager.approval_pin_hash = make_password("5678")
        manager.save(update_fields=["approval_pin_hash"])
        manager.refresh_from_db()
        self.assertEqual(manager.approval_pin_failed_attempts, 0)
        self.assertIsNone(manager.approval_pin_locked_until)
        self.assertTrue(verify_manager_approval_pin(manager, "5678").valid)

    def test_manager_can_rotate_own_password_and_approval_pin(self):
        manager = User.objects.create_user(
            email="manager-security@example.com",
            username="manager-security",
            password="StrongPass123!",
            role=UserRole.MANAGER,
            approval_pin_hash=make_password("1234"),
            approval_pin_failed_attempts=3,
        )
        self.client.force_authenticate(manager)

        response = self.client.patch(
            "/api/v1/auth/me/security",
            {
                "current_password": "StrongPass123!",
                "new_password": "NewStrongPass123!",
                "approval_pin": "5678",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("new_password", response.data)
        self.assertNotIn("approval_pin", response.data)
        manager.refresh_from_db()
        self.assertTrue(manager.check_password("NewStrongPass123!"))
        self.assertTrue(verify_manager_approval_pin(manager, "5678").valid)
        self.assertEqual(manager.approval_pin_failed_attempts, 0)
        self.assertIsNone(manager.approval_pin_locked_until)

    def test_self_security_endpoint_rejects_wrong_current_password(self):
        manager = User.objects.create_user(
            email="manager-security-denied@example.com",
            username="manager-security-denied",
            password="StrongPass123!",
            role=UserRole.MANAGER,
            approval_pin_hash=make_password("1234"),
        )
        self.client.force_authenticate(manager)

        response = self.client.post(
            "/api/v1/auth/me/security",
            {
                "current_password": "WrongPass123!",
                "approval_pin": "5678",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        manager.refresh_from_db()
        self.assertTrue(verify_manager_approval_pin(manager, "1234").valid)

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
