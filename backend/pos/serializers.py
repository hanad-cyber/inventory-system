from decimal import Decimal

from rest_framework import serializers

from pos.models import CashierShift, Payment, PaymentMethod, Return, ReturnItem, Sale, SaleItem


class SaleItemInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False)
    serial_numbers = serializers.ListField(
        child=serializers.CharField(max_length=120),
        required=False,
        allow_empty=True,
    )


class PaymentInputSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=PaymentMethod.choices)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    provider_ref = serializers.CharField(required=False, allow_blank=True)
    metadata = serializers.JSONField(required=False)


class SaleCreateSerializer(serializers.Serializer):
    items = SaleItemInputSerializer(many=True)
    payments = PaymentInputSerializer(many=True)
    tax = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))


class ReturnItemInputSerializer(serializers.Serializer):
    sale_item_id = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    serial_numbers = serializers.ListField(
        child=serializers.CharField(max_length=120),
        required=False,
        allow_empty=True,
    )


class ReturnCreateSerializer(serializers.Serializer):
    sale_id = serializers.UUIDField()
    reason = serializers.CharField(max_length=255)
    items = ReturnItemInputSerializer(many=True)


class ShiftOpenSerializer(serializers.Serializer):
    opening_float = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))


class ShiftCloseSerializer(serializers.Serializer):
    counted_total = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))


class SaleItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)

    class Meta:
        model = SaleItem
        fields = ("id", "product", "product_name", "product_sku", "qty", "unit_price", "line_total", "serial_numbers")


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ("id", "method", "amount", "status", "provider_ref", "metadata", "created_at")


class SaleSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)

    class Meta:
        model = Sale
        fields = (
            "id",
            "receipt_no",
            "cashier",
            "status",
            "subtotal",
            "tax",
            "discount",
            "total",
            "paid_total",
            "created_at",
            "updated_at",
            "items",
            "payments",
        )


class ReturnItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReturnItem
        fields = ("id", "sale_item", "qty", "line_refund", "serial_numbers")


class ReturnSerializer(serializers.ModelSerializer):
    items = ReturnItemSerializer(many=True, read_only=True)

    class Meta:
        model = Return
        fields = ("id", "sale", "cashier", "reason", "refund_total", "created_at", "items")


class CashierShiftSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashierShift
        fields = (
            "id",
            "cashier",
            "opened_at",
            "closed_at",
            "opening_float",
            "expected_total",
            "counted_total",
            "variance",
        )
