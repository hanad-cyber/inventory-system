from decimal import Decimal
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from pos.models import (
    CashierShift,
    DiscountApproval,
    DiscountApprovalRequest,
    Payment,
    PaymentMethod,
    Return,
    ReturnExchangeRequest,
    ReturnItem,
    Sale,
    SaleItem,
)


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
    payments = PaymentInputSerializer(many=True, allow_empty=True)
    tax = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))
    # Kept as an explicit field so old clients receive a clear error instead of
    # silently losing a submitted discount. All non-zero discounts now require
    # a one-time manager approval ID.
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))
    discount_approval_id = serializers.UUIDField(required=False, allow_null=True)
    discount_request_id = serializers.UUIDField(required=False, allow_null=True)
    customer_phone = serializers.CharField(required=False, allow_blank=True, max_length=32)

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


class DiscountRequestCreateSerializer(serializers.Serializer):
    items = SaleItemInputSerializer(many=True, allow_empty=True)
    requested_discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=True,
        min_value=Decimal("0.00"),
        error_messages={"required": "Discount amount is required."},
    )
    reason = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        allow_blank=False,
        error_messages={"required": "Reason is required.", "blank": "Reason is required."},
    )

    def validate_requested_discount(self, value):
        if value <= Decimal("0.00"):
            raise serializers.ValidationError("Discount must be greater than zero.")
        return value

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError("Cart is empty.")
        return value


class DiscountRequestApplySerializer(serializers.Serializer):
    items = SaleItemInputSerializer(many=True, allow_empty=False)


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


class DiscountRequestSerializer(serializers.ModelSerializer):
    reviewed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = DiscountApprovalRequest
        fields = (
            "id",
            "cart_subtotal",
            "requested_discount",
            "final_total",
            "reason",
            "status",
            "requested_at",
            "expires_at",
            "reviewed_by_name",
            "reviewed_at",
            "rejection_reason",
            "applied_at",
        )

    def get_reviewed_by_name(self, discount_request):
        reviewer = discount_request.reviewed_by
        if reviewer is None:
            return ""
        return reviewer.get_full_name().strip() or reviewer.email


class DiscountRequestApprovalSerializer(DiscountRequestSerializer):
    cashier_name = serializers.SerializerMethodField()
    cashier_email = serializers.EmailField(source="cashier.email", read_only=True)

    class Meta(DiscountRequestSerializer.Meta):
        fields = DiscountRequestSerializer.Meta.fields + ("cashier_name", "cashier_email")

    def get_cashier_name(self, discount_request):
        cashier = discount_request.cashier
        return cashier.get_full_name().strip() or cashier.email


class DiscountRequestRejectSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(required=False, allow_blank=True, max_length=255, trim_whitespace=True)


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


class ExchangeCreateSerializer(ReturnCreateSerializer):
    condition = serializers.ChoiceField(choices=["sellable", "opened_sellable", "damaged", "not_sellable"])
    replacement_items = SaleItemInputSerializer(many=True, required=False, allow_empty=True)
    receipt_confirmed = serializers.BooleanField(default=True)

    def validate(self, attrs):
        sale_item_ids = [item["sale_item_id"] for item in attrs["items"]]
        if len(sale_item_ids) != len(set(sale_item_ids)):
            raise serializers.ValidationError({"items": "Each original sale item can be returned only once per exchange."})
        return attrs


class ReturnExchangeRequestSerializer(serializers.ModelSerializer):
    cashier_name = serializers.SerializerMethodField()
    reviewed_by_name = serializers.SerializerMethodField()
    receipt_no = serializers.CharField(source="sale.receipt_no", read_only=True)
    customer_phone = serializers.CharField(source="sale.customer_phone", read_only=True)

    class Meta:
        model = ReturnExchangeRequest
        fields = (
            "id", "sale", "receipt_no", "customer_phone", "cashier", "cashier_name", "reason", "condition",
            "receipt_confirmed", "returned_items", "replacement_items", "return_credit", "replacement_total",
            "customer_difference", "status", "reviewed_by", "reviewed_by_name", "reviewed_at", "rejection_reason",
            "requested_at", "completed_return",
        )
        read_only_fields = fields

    def get_cashier_name(self, request):
        return request.cashier.get_full_name().strip() or request.cashier.email

    def get_reviewed_by_name(self, request):
        if request.reviewed_by is None:
            return ""
        return request.reviewed_by.get_full_name().strip() or request.reviewed_by.email


class ReturnExchangeRequestRejectSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(required=False, allow_blank=True, max_length=255, trim_whitespace=True)


class ShiftOpenSerializer(serializers.Serializer):
    opening_float = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), default=Decimal("0"))


class ShiftCloseSerializer(serializers.Serializer):
    counted_total = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))


class SaleItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    returned_quantity = serializers.SerializerMethodField()
    returnable_quantity = serializers.SerializerMethodField()

    class Meta:
        model = SaleItem
        fields = ("id", "product", "product_name", "product_sku", "qty", "unit_price", "line_total", "serial_numbers", "returned_quantity", "returnable_quantity")

    def get_returned_quantity(self, sale_item):
        return sale_item.returnitem_set.aggregate(total=Sum("qty")).get("total") or Decimal("0")

    def get_returnable_quantity(self, sale_item):
        return max(sale_item.qty - self.get_returned_quantity(sale_item), Decimal("0"))


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ("id", "method", "amount", "status", "provider_ref", "metadata", "created_at")


class SaleSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    discount_approved_by_email = serializers.EmailField(source="discount_approved_by.email", read_only=True, allow_null=True)
    masked_customer_phone = serializers.SerializerMethodField()
    return_deadline = serializers.SerializerMethodField()
    return_status = serializers.SerializerMethodField()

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
            "customer_phone",
            "masked_customer_phone",
            "created_at",
            "updated_at",
            "return_deadline",
            "return_status",
            "items",
            "payments",
        )

    def get_masked_customer_phone(self, sale):
        phone = sale.customer_phone or ""
        if len(phone) <= 4:
            return "*" * len(phone)
        return f"{phone[:3]}***{phone[-4:]}"

    def get_return_deadline(self, sale):
        return (timezone.localtime(sale.created_at).date() + timedelta(days=7)).isoformat()

    def get_return_status(self, sale):
        sold = sale.items.aggregate(total=Sum("qty")).get("total") or Decimal("0")
        returned = ReturnItem.objects.filter(sale_item__sale=sale).aggregate(total=Sum("qty")).get("total") or Decimal("0")
        if sold and returned >= sold:
            return "fully_returned"
        if returned:
            return "partially_returned"
        return "returnable"


class ReturnItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReturnItem
        fields = ("id", "sale_item", "qty", "line_refund", "serial_numbers")


class ReturnSerializer(serializers.ModelSerializer):
    items = ReturnItemSerializer(many=True, read_only=True)

    class Meta:
        model = Return
        fields = ("id", "sale", "cashier", "reason", "refund_total", "status", "condition", "restocked", "receipt_confirmed", "exchange_sale", "customer_difference", "approved_by", "approved_at", "approval_reason", "exception_reason", "completed_at", "created_at", "items")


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
