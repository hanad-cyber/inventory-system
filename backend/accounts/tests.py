from io import BytesIO

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken
from PIL import Image

from accounts.models import PosSession, User, UserRole
from accounts.pos_sessions import create_pos_session
from accounts.pin_security import verify_manager_approval_pin
from inventory.models import AuditEvent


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
        self.assertEqual(login_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(login_response.data["detail"], "Account inactive. Contact your manager or administrator.")


class UserAccountWorkflowTests(APITestCase):
    password = "StrongPass123!"
    new_password = "NewStrongPass123!"

    def setUp(self):
        cache.clear()
        self.admin = self.make_user("admin", UserRole.ADMIN)
        self.manager = self.make_user("manager", UserRole.MANAGER)
        self.clerk = self.make_user("clerk", UserRole.CLERK)
        self.cashier = self.make_user("cashier", UserRole.CASHIER, pin="1234")

    def make_user(self, name, role, *, pin=None):
        return User.objects.create_user(
            email=f"{name}@example.com",
            username=name,
            password=self.password,
            role=role,
            cashier_pin_hash=make_password(pin) if pin else None,
        )

    def reset_password(self, actor, target, password=None):
        self.client.force_authenticate(actor)
        return self.client.post(
            f"/api/v1/users/{target.id}/reset-password/",
            {"password": password or self.new_password, "password_confirm": password or self.new_password},
            format="json",
        )

    def test_password_reset_permissions_hashing_audit_and_secret_safety(self):
        previous_cashier_refresh = RefreshToken.for_user(self.cashier)
        create_pos_session(self.cashier)
        for target in (self.admin, self.manager, self.clerk, self.cashier):
            response = self.reset_password(self.admin, target)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertNotIn("password", response.data)
            target.refresh_from_db()
            self.assertTrue(target.check_password(self.new_password))
            self.assertNotEqual(target.password, self.new_password)

        self.assertFalse(PosSession.objects.filter(user=self.cashier, revoked_at__isnull=True).exists())
        self.client.force_authenticate(None)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                {"email": self.clerk.email, "password": self.password},
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                {"email": self.clerk.email, "password": self.new_password},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )
        self.client.cookies.pop(settings.JWT_COOKIE_ACCESS, None)
        self.client.cookies.pop(settings.JWT_COOKIE_REFRESH, None)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/cashier-login",
                {"email": self.cashier.email, "password": self.password, "pin": "1234"},
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/cashier-login",
                {"email": self.cashier.email, "password": self.new_password, "pin": "1234"},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )
        self.client.cookies.pop(settings.JWT_COOKIE_REFRESH, None)
        self.assertEqual(
            self.client.post("/api/v1/auth/refresh", {"refresh": str(previous_cashier_refresh)}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        for target in (self.clerk, self.cashier):
            response = self.reset_password(self.manager, target, "ManagerReset123!")
            self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.assertEqual(self.reset_password(self.manager, self.admin).status_code, status.HTTP_403_FORBIDDEN)
        another_manager = self.make_user("another-manager", UserRole.MANAGER)
        self.assertEqual(self.reset_password(self.manager, another_manager).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.reset_password(self.clerk, self.cashier).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.reset_password(self.cashier, self.clerk).status_code, status.HTTP_403_FORBIDDEN)

        audit = AuditEvent.objects.filter(event_type="user_password_reset", entity_id=self.cashier.id).latest("created_at")
        self.assertEqual(audit.actor_id, self.manager.id)
        self.assertEqual(audit.entity_type, "User")
        self.assertEqual(audit.metadata["target_role"], UserRole.CASHIER)
        self.assertIsNotNone(audit.created_at)
        self.assertNotIn("password", str(audit.metadata).lower())
        self.assertNotIn("newstrongpass", str(audit.metadata).lower())
        self.assertNotIn("managerreset123", str(audit.metadata).lower())
        self.assertNotIn(self.cashier.password, str(audit.metadata))

    def test_cashier_pin_reset_permissions_revokes_pos_and_clears_lockout(self):
        self.cashier.cashier_pin_failed_attempts = 3
        self.cashier.cashier_pin_locked_until = timezone.now()
        self.cashier.save(update_fields=["cashier_pin_failed_attempts", "cashier_pin_locked_until"])
        create_pos_session(self.cashier)
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            f"/api/v1/users/{self.cashier.id}/reset-cashier-pin/",
            {"pin": "5678", "pin_confirm": "5678"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("pin", response.data)
        self.cashier.refresh_from_db()
        self.assertFalse(check_password("1234", self.cashier.cashier_pin_hash))
        self.assertTrue(check_password("5678", self.cashier.cashier_pin_hash))
        self.assertEqual(self.cashier.cashier_pin_failed_attempts, 0)
        self.assertIsNone(self.cashier.cashier_pin_locked_until)
        self.assertFalse(PosSession.objects.filter(user=self.cashier, revoked_at__isnull=True).exists())
        self.client.force_authenticate(None)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/cashier-login",
                {"email": self.cashier.email, "password": self.password, "pin": "1234"},
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/cashier-login",
                {"email": self.cashier.email, "password": self.password, "pin": "5678"},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )

        audit = AuditEvent.objects.filter(event_type="cashier_pin_reset", entity_id=self.cashier.id).latest("created_at")
        self.assertEqual(audit.actor_id, self.admin.id)
        self.assertEqual(audit.entity_type, "User")
        self.assertEqual(audit.metadata["target_role"], UserRole.CASHIER)
        self.assertIsNotNone(audit.created_at)
        self.assertNotIn("5678", str(audit.metadata))
        self.assertNotIn("1234", str(audit.metadata))
        self.assertNotIn(self.cashier.cashier_pin_hash, str(audit.metadata))
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(f"/api/v1/users/{self.cashier.id}/reset-cashier-pin/", {"pin": "4321", "pin_confirm": "4321"}, format="json").status_code, status.HTTP_200_OK)
        self.client.force_authenticate(self.clerk)
        self.assertEqual(self.client.post(f"/api/v1/users/{self.cashier.id}/reset-cashier-pin/", {"pin": "4321", "pin_confirm": "4321"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.cashier)
        self.assertEqual(self.client.post(f"/api/v1/users/{self.cashier.id}/reset-cashier-pin/", {"pin": "4321", "pin_confirm": "4321"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(f"/api/v1/users/{self.clerk.id}/reset-cashier-pin/", {"pin": "4321", "pin_confirm": "4321"}, format="json").status_code, status.HTTP_403_FORBIDDEN)

    def test_role_creation_and_management_restrictions(self):
        self.client.force_authenticate(self.admin)
        for role in UserRole.values:
            response = self.client.post("/api/v1/users/", {"email": f"new-{role}@example.com", "first_name": "New", "last_name": role, "role": role, "password": self.password, "password_confirm": self.password, **({"cashier_pin": "1234", "cashier_pin_confirm": "1234"} if role == UserRole.CASHIER else {})}, format="json")
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertNotIn("username", response.data)

        self.client.force_authenticate(self.manager)
        for role in (UserRole.CLERK, UserRole.CASHIER):
            response = self.client.post("/api/v1/users/", {"email": f"manager-{role}@example.com", "role": role, "password": self.password, "password_confirm": self.password, **({"cashier_pin": "1234", "cashier_pin_confirm": "1234"} if role == UserRole.CASHIER else {})}, format="json")
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        for role in (UserRole.ADMIN, UserRole.MANAGER):
            self.assertEqual(self.client.post("/api/v1/users/", {"email": f"blocked-{role}@example.com", "role": role, "password": self.password, "password_confirm": self.password}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f"/api/v1/users/{self.admin.id}/", {"first_name": "No"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f"/api/v1/users/{self.manager.id}/", {"first_name": "No"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f"/api/v1/users/{self.clerk.id}/", {"role": UserRole.ADMIN}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f"/api/v1/users/{self.clerk.id}/", {"role": UserRole.MANAGER}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.clerk)
        self.assertEqual(self.client.get("/api/v1/users/").status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.cashier)
        self.assertEqual(self.client.get("/api/v1/users/").status_code, status.HTTP_403_FORBIDDEN)

    def test_inactive_login_messages_and_reactivation_preserve_user_and_pos_history(self):
        previous_cashier_refresh = RefreshToken.for_user(self.cashier)
        create_pos_session(self.cashier)
        self.client.force_authenticate(self.admin)
        response = self.client.patch(f"/api/v1/users/{self.cashier.id}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(User.objects.filter(id=self.cashier.id).exists())
        self.assertEqual(PosSession.objects.filter(user=self.cashier).count(), 1)
        self.assertFalse(PosSession.objects.filter(user=self.cashier, revoked_at__isnull=True).exists())
        self.client.force_authenticate(None)
        self.client.cookies.pop(settings.JWT_COOKIE_REFRESH, None)
        self.assertEqual(
            self.client.post("/api/v1/auth/refresh", {"refresh": str(previous_cashier_refresh)}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        deactivation_audit = AuditEvent.objects.filter(event_type="user_deactivated", entity_id=self.cashier.id).latest("created_at")
        self.assertEqual(deactivation_audit.actor_id, self.admin.id)
        self.assertEqual(deactivation_audit.metadata["target_role"], UserRole.CASHIER)
        workspace_inactive = self.client.post("/api/v1/auth/login", {"email": self.cashier.email, "password": self.password}, format="json")
        self.assertEqual(workspace_inactive.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(workspace_inactive.data["detail"], "Account inactive. Contact your manager or administrator.")
        inactive = self.client.post("/api/v1/auth/cashier-login", {"email": self.cashier.email, "password": self.password, "pin": "1234"}, format="json")
        self.assertEqual(inactive.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(inactive.data["detail"], "Account inactive. Contact your manager or administrator.")
        wrong_password = self.client.post("/api/v1/auth/cashier-login", {"email": self.cashier.email, "password": "WrongPass123!", "pin": "1234"}, format="json")
        self.assertEqual(wrong_password.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong_password.data["detail"], "Invalid email or password.")
        unknown = self.client.post("/api/v1/auth/login", {"email": "missing@example.com", "password": self.password}, format="json")
        self.assertEqual(unknown.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(unknown.data["detail"], "Invalid email or password.")
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch(f"/api/v1/users/{self.cashier.id}/", {"is_active": True}, format="json").status_code, status.HTTP_200_OK)
        activation_audit = AuditEvent.objects.filter(event_type="user_activated", entity_id=self.cashier.id).latest("created_at")
        self.assertEqual(activation_audit.actor_id, self.admin.id)
        self.assertEqual(activation_audit.metadata["target_role"], UserRole.CASHIER)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post("/api/v1/auth/cashier-login", {"email": self.cashier.email, "password": self.password, "pin": "1234"}, format="json").status_code, status.HTTP_200_OK)
