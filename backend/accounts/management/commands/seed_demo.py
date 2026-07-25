from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand

from accounts.models import User, UserRole
from catalog.models import Product
from inventory.models import InventoryBalance


class Command(BaseCommand):
    help = "Seed demo users and catalog data"

    def handle(self, *args, **options):
        users = [
            ("admin@example.com", "admin", UserRole.ADMIN, None, None),
            ("manager@example.com", "manager", UserRole.MANAGER, None, "1234"),
            ("clerk@example.com", "clerk", UserRole.CLERK, None, None),
            ("cashier@example.com", "cashier", UserRole.CASHIER, "1234", None),
        ]

        for email, username, role, cashier_pin, approval_pin in users:
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "username": username,
                    "role": role,
                    "is_active": True,
                    "cashier_pin_hash": make_password(cashier_pin) if cashier_pin else None,
                    "approval_pin_hash": make_password(approval_pin) if approval_pin else None,
                },
            )
            if created:
                user.set_password("StrongPass123!")
                user.save()
                self.stdout.write(self.style.SUCCESS(f"Created user {email}"))
            elif role == UserRole.MANAGER and not user.approval_pin_hash:
                user.approval_pin_hash = make_password(approval_pin)
                user.save(update_fields=["approval_pin_hash", "updated_at"])

        products = [
            ("SKU-BAT-001", "Battery Pack", "Power", "pcs", "19.99", "15"),
            ("SKU-CAB-002", "USB-C Cable 2m", "Accessories", "pcs", "8.50", "30"),
            ("SKU-CHG-003", "Fast Charger", "Power", "pcs", "24.00", "18"),
        ]

        for sku, name, category, unit, price, reorder_level in products:
            product, _ = Product.objects.get_or_create(
                sku=sku,
                defaults={
                    "name": name,
                    "category": category,
                    "unit": unit,
                    "selling_price": price,
                    "reorder_level": reorder_level,
                },
            )
            InventoryBalance.objects.get_or_create(product=product, defaults={"quantity_on_hand": "50"})

        self.stdout.write(self.style.SUCCESS("Demo seed complete."))
