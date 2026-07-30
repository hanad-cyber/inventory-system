from decimal import Decimal

from rest_framework import serializers

from pos.models import CashierShift, DiscountApproval, Payment, PaymentMethod, Return, ReturnItem, Sale, SaleItem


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

    def validate_method(self, value):
        # A client-supplied reference is not proof that a card or mobile-money
        # payment actually happened. Those methods stay unavailable until this
        # endpoint is connected to, and verifies with, the payment provider.
        if value != PaymentMethod.CASH:
            raise serializers.ValidationError(
                "Only cash payments are supported until a verified card or mobile-money payment integration is enabled."
            )
        return value


class SaleCreateSerializer(serializers.Serializer):
    items = SaleItemInputSerializer(many=True, allow_empty=False)
    payments = PaymentInputSerializer(many=True, allow_empty=False)
    tax = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))
    # Kept as an explicit field so old clients receive a clear error instead of
    # silently losing a submitted discount. All non-zero discounts now require
    # a one-time manager approval ID.
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))
    discount_approval_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_tax(self, value):
        if value != Decimal("0.00"):
            raise serializers.ValidationError(
                "Tax is not used. New sales must have tax 0."
            )
        return Decimal("0.00")

    def validate_discount(self, value):
        if value != Decimal("0.00"):
            raise serializers.ValidationError("Request a manager-approved discount instead of submitting a direct discount.")
        return value


class DiscountApprovalRequestSerializer(serializers.Serializer):
    items = SaleItemInputSerializer(many=True, allow_empty=False)
    tax = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    reason = serializers.CharField(max_length=255, min_length=3, trim_whitespace=True)
    manager_email = serializers.EmailField()
    manager_pin = serializers.RegexField(r"^\d{4,6}$", write_only=True)

    def validate_tax(self, value):
        if value != Decimal("0.00"):
            raise serializers.ValidationError(
                "Tax is not used. New sales must have tax 0."
            )
        return Decimal("0.00")


class DiscountApprovalSerializer(serializers.ModelSerializer):
    approved_by_email = serializers.EmailField(source="approved_by.email", read_only=True)
    total_after_discount = serializers.SerializerMethodField()

    class Meta:
        model = DiscountApproval
        fields = (
            "id",
            "approved_subtotal",
            "tax_amount",
            "discount_amount",
            "reason",
            "expires_at",
            "approved_by_email",
            "total_after_discount",
        )

    def get_total_after_discount(self, approval):
        return max(
            approval.approved_subtotal - approval.discount_amount,
            Decimal("0.00"),
        )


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
    discount_approved_by_email = serializers.EmailField(source="discount_approved_by.email", read_only=True, allow_null=True)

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
            "discount_reason",
            "discount_approved_by",
            "discount_approved_by_email",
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
