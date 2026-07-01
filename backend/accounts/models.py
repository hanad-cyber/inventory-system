import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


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
        "approve_adjustment",
        "manage_suppliers",
        "view_sales",
        "view_receipts"
    ],
    UserRole.CLERK: [
        "view_catalog",
        "view_inventory",
        "manage_inventory",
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
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.lower().strip()
        super().save(*args, **kwargs)
