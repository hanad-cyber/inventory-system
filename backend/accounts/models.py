import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class UserRole(models.TextChoices):
    ADMIN = "admin", "Admin"
    MANAGER = "manager", "Manager"
    CLERK = "clerk", "Clerk"
    CASHIER = "cashier", "Cashier"


ROLE_PERMISSIONS = {
    # ADMIN has all permissions via the wildcard "*" (including exclusive permissions like 'manage_system' and 'view_financials')
    UserRole.ADMIN: ["*"],
    UserRole.MANAGER: [
        "view_dashboard",
        "view_analytics",
        "view_reports",
        "manage_users",
        "view_catalog",
        "manage_catalog",
        "view_inventory",
        "manage_inventory",
        "create_adjustment",
        "manage_stock_take",
        "complete_stock_take",
        "view_purchase_orders",
        "create_purchase_order",
        "approve_purchase_order",
        "receive_purchase_order",
        "cancel_purchase_order",
        "approve_adjustment",
        "approve_discount",
        "manage_suppliers",
        "view_sales",
        "view_receipts"
    ],
    UserRole.CLERK: [
        "view_catalog",
        "view_inventory",
        "create_adjustment",
        "manage_stock_take",
        "view_purchase_orders",
        "create_purchase_order",
        "receive_purchase_order",
        "manage_suppliers"
    ],
    UserRole.CASHIER: [
        "view_catalog",
        "process_sale",
        "view_receipts"
    ],
}


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=UserRole.choices, default=UserRole.CLERK)
    profile_image = models.ImageField(upload_to="users/", blank=True, null=True)
    cashier_pin_hash = models.CharField(max_length=128, blank=True, null=True)
    approval_pin_hash = models.CharField(max_length=128, blank=True, null=True)
    # PIN-verification lockout state lives on the account so it is enforced by
    # every application worker, rather than by a browser or in-process cache.
    cashier_pin_failed_attempts = models.PositiveSmallIntegerField(default=0)
    cashier_pin_locked_until = models.DateTimeField(blank=True, null=True)
    approval_pin_failed_attempts = models.PositiveSmallIntegerField(default=0)
    approval_pin_locked_until = models.DateTimeField(blank=True, null=True)
    # Incremented whenever a security-sensitive account change invalidates terminal access.
    pos_session_version = models.PositiveBigIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    def save(self, *args, **kwargs):
        security_fields = ("password", "cashier_pin_hash", "approval_pin_hash", "role", "is_active")
        revoke_pos_sessions = False
        cashier_pin_changed = False
        approval_pin_changed = False
        role_changed = False

        if self.pk:
            previous = (
                type(self)
                .objects.filter(pk=self.pk)
                .values(*security_fields, "pos_session_version")
                .first()
            )
            if previous:
                cashier_pin_changed = previous["cashier_pin_hash"] != self.cashier_pin_hash
                approval_pin_changed = previous["approval_pin_hash"] != self.approval_pin_hash
                role_changed = previous["role"] != self.role

                if cashier_pin_changed or role_changed:
                    self.cashier_pin_failed_attempts = 0
                    self.cashier_pin_locked_until = None
                if approval_pin_changed or role_changed:
                    self.approval_pin_failed_attempts = 0
                    self.approval_pin_locked_until = None

                if any(previous[field] != getattr(self, field) for field in security_fields):
                    revoke_pos_sessions = True
                    self.pos_session_version = previous["pos_session_version"] + 1

                update_fields = kwargs.get("update_fields")
                if update_fields is not None:
                    fields_to_save = set(update_fields)
                    if revoke_pos_sessions:
                        fields_to_save.add("pos_session_version")
                    if cashier_pin_changed or role_changed:
                        fields_to_save.update({"cashier_pin_failed_attempts", "cashier_pin_locked_until"})
                    if approval_pin_changed or role_changed:
                        fields_to_save.update({"approval_pin_failed_attempts", "approval_pin_locked_until"})
                    kwargs["update_fields"] = fields_to_save

        if self.email:
            self.email = self.email.lower().strip()
        if not self.username and self.email:
            # Django's inherited username remains an internal compatibility
            # field; staff never see or manage it.
            base_username = self.email.split("@", 1)[0][:140] or "user"
            candidate = base_username
            suffix = 2
            while type(self).objects.exclude(pk=self.pk).filter(username=candidate).exists():
                candidate = f"{base_username[:130]}-{suffix}"
                suffix += 1
            self.username = candidate
        super().save(*args, **kwargs)

        if revoke_pos_sessions:
            PosSession.objects.filter(user_id=self.pk, revoked_at__isnull=True).update(revoked_at=timezone.now())


class PosSession(models.Model):
    """A revocable, server-backed POS-terminal unlock for one cashier."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pos_sessions")
    token_digest = models.CharField(max_length=64, unique=True)
    user_session_version = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "revoked_at", "expires_at"], name="accounts_pos_user_active_idx"),
        ]
