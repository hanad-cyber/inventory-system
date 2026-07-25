from decimal import Decimal

from rest_framework import serializers

from accounts.models import ROLE_PERMISSIONS
from .models import Product, Supplier


class ProductSerializer(serializers.ModelSerializer):
    quantity_on_hand = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        source="inventory_balance.quantity_on_hand",
        read_only=True,
    )

    class Meta:
        model = Product
        fields = (
            "id",
            "sku",
            "name",
            "category",
            "unit",
            "reorder_level",
            "avg_cost",
            "selling_price",
            "is_active",
            "requires_serial_number",
            "quantity_on_hand",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "avg_cost", "created_at", "updated_at")

    def validate_selling_price(self, value):
        if value < Decimal("0"):
            raise serializers.ValidationError("Selling price cannot be negative.")
        return value

    def validate_reorder_level(self, value):
        if value < Decimal("0"):
            raise serializers.ValidationError("Reorder level cannot be negative.")
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        user_permissions = ROLE_PERMISSIONS.get(getattr(user, "role", None), [])
        can_view_cost = "*" in user_permissions or any(
            permission in user_permissions
            for permission in {"manage_inventory", "view_reports", "view_analytics"}
        )
        if not can_view_cost:
            data.pop("avg_cost", None)
        return data


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = (
            "id",
            "name",
            "phone",
            "email",
            "address",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
