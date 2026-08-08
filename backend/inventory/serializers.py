from collections import defaultdict
from decimal import Decimal

from rest_framework import serializers
from django.utils import timezone

from catalog.models import Product, Supplier
from inventory.models import (
    AdjustmentRequest,
    PurchaseOrder,
    PurchaseOrderLine,
    StockTakeLine,
    StockTakeSession,
    StockTransaction,
    StockTransactionType,
)


class StockTransactionSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    performed_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    movement_label = serializers.SerializerMethodField()
    source = serializers.SerializerMethodField()
    business_reference = serializers.SerializerMethodField()
    previous_stock = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True, allow_null=True)
    new_stock = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True, allow_null=True)

    class Meta:
        model = StockTransaction
        fields = (
            "id",
            "product",
            "product_name",
            "product_sku",
            "type",
            "qty_delta",
            "unit_cost",
            "reference_type",
            "reference_id",
            "reason",
            "reference_note",
            "performed_by",
            "performed_by_name",
            "approved_by",
            "approved_by_name",
            "movement_label",
            "source",
            "business_reference",
            "previous_stock",
            "new_stock",
            "created_at",
        )

    @staticmethod
    def _user_name(user):
        if not user:
            return None
        return f"{user.first_name} {user.last_name}".strip() or user.email

    def get_performed_by_name(self, obj):
        return self._user_name(obj.performed_by)

    def get_approved_by_name(self, obj):
        return self._user_name(obj.approved_by)

    def get_movement_label(self, obj):
        if obj.reference_type == "purchase_order":
            return "Purchase"
        if obj.reference_type == "exchange_sale":
            return "Exchange Sale"
        if obj.reference_type == "return":
            return "Return"
        if obj.type == StockTransactionType.SALE:
            return "Sale"
        if obj.type == StockTransactionType.RETURN:
            return "Return"
        if obj.reference_type == "stock_take":
            return "Stock Take Correction"
        if obj.type == StockTransactionType.ISSUE or obj.qty_delta < 0:
            return "Manual Adjustment Out"
        if obj.type == StockTransactionType.PURCHASE or obj.qty_delta > 0:
            return "Manual Adjustment In"
        return "Adjustment"

    def get_source(self, obj):
        return {
            "purchase_order": "Purchase Order",
            "sale": "POS",
            "exchange_sale": "POS Exchange",
            "return": "Return",
            "stock_take": "Stock Take Correction",
            "adjustment": "Adjustment Request",
            "purchase": "Manual Stock In",
            "issue": "Manual Stock Out",
        }.get(obj.reference_type, obj.reference_type.replace("_", " ").title() or "Inventory")

    def get_business_reference(self, obj):
        return self.context.get("business_references", {}).get(str(obj.id))


class PurchaseSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    reason = serializers.CharField(required=True, allow_blank=False, max_length=255)
    reference_no = serializers.CharField(required=False, allow_blank=True, max_length=255)

    def validate_reason(self, value):
        if value.strip().lower() == "other":
            raise serializers.ValidationError("Provide a short explanation when Other is selected.")
        return value


class IssueSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    reason = serializers.CharField(required=True, allow_blank=False, max_length=255)
    reference_no = serializers.CharField(required=False, allow_blank=True, max_length=255)

    def validate_reason(self, value):
        if value.strip().lower() == "other":
            raise serializers.ValidationError("Provide a short explanation when Other is selected.")
        return value


class AdjustmentCreateSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    delta_qty = serializers.DecimalField(max_digits=14, decimal_places=2)
    reason = serializers.CharField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate_delta_qty(self, value):
        if value == 0:
            raise serializers.ValidationError("delta_qty cannot be zero")
        return value

    def validate(self, attrs):
        if attrs["reason"].strip().lower() == "other" and not attrs.get("note", "").strip():
            raise serializers.ValidationError({"note": "Explain the adjustment when Other is selected."})
        return attrs


class AdjustmentReviewSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True)


class AdjustmentRequestSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    requested_by_email = serializers.EmailField(source="requested_by.email", read_only=True)
    reviewed_by_email = serializers.EmailField(source="reviewed_by.email", read_only=True)
    requester_name = serializers.SerializerMethodField()

    class Meta:
        model = AdjustmentRequest
        fields = (
            "id",
            "product",
            "product_name",
            "product_sku",
            "delta_qty",
            "reason",
            "note",
            "status",
            "requested_by",
            "requested_by_email",
            "requester_name",
            "reviewed_by",
            "reviewed_by_email",
            "reviewed_at",
            "review_note",
            "created_at",
            "updated_at",
        )

    def get_requester_name(self, obj):
        if not obj.requested_by:
            return "Unknown"
        return f"{obj.requested_by.first_name} {obj.requested_by.last_name}".strip() or obj.requested_by.email


class PurchaseOrderLineSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    remaining_qty = serializers.SerializerMethodField()
    item_total = serializers.SerializerMethodField()
    ordered_unit_cost = serializers.DecimalField(
        source="unit_cost",
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )
    ordered_total = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrderLine
        fields = (
            "id",
            "product",
            "product_name",
            "product_sku",
            "qty_ordered",
            "qty_received",
            "remaining_qty",
            "unit_cost",
            "item_total",
            "ordered_unit_cost",
            "ordered_total",
            "created_at",
            "updated_at",
        )

    def get_remaining_qty(self, obj):
        return max(obj.qty_ordered - obj.qty_received, Decimal("0"))

    def get_item_total(self, obj):
        return f"{obj.qty_ordered * obj.unit_cost:.2f}"

    def get_ordered_total(self, obj):
        return self.get_item_total(obj)


class PurchaseOrderReceiptHistorySerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    quantity_received = serializers.DecimalField(
        source="qty_delta",
        max_digits=14,
        decimal_places=2,
        read_only=True,
    )
    actual_unit_cost = serializers.DecimalField(
        source="unit_cost",
        max_digits=12,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )
    actual_total = serializers.SerializerMethodField()
    received_at = serializers.DateTimeField(source="created_at", read_only=True)
    received_by = serializers.UUIDField(source="performed_by_id", read_only=True)
    received_by_email = serializers.EmailField(
        source="performed_by.email",
        read_only=True,
    )
    purchase_order_id = serializers.UUIDField(
        source="reference_id",
        read_only=True,
    )
    purchase_order_reference = serializers.SerializerMethodField()

    class Meta:
        model = StockTransaction
        fields = (
            "id",
            "product",
            "product_name",
            "product_sku",
            "quantity_received",
            "actual_unit_cost",
            "actual_total",
            "received_at",
            "received_by",
            "received_by_email",
            "purchase_order_id",
            "purchase_order_reference",
        )

    def get_actual_total(self, obj):
        if obj.unit_cost is None:
            return None
        return f"{obj.qty_delta * obj.unit_cost:.2f}"

    def get_purchase_order_reference(self, obj):
        return self.context.get("purchase_order_no", str(obj.reference_id))


class PurchaseOrderListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        orders = list(data.all() if hasattr(data, "all") else data)
        order_ids = [order.id for order in orders]
        transactions_by_order = defaultdict(list)
        if order_ids:
            transactions = (
                StockTransaction.objects.filter(
                    type=StockTransactionType.PURCHASE,
                    reference_type="purchase_order",
                    reference_id__in=order_ids,
                    qty_delta__gt=0,
                )
                .select_related("product", "performed_by")
                .order_by("created_at", "id")
            )
            for transaction in transactions:
                transactions_by_order[transaction.reference_id].append(
                    transaction
                )
        for order in orders:
            order._receipt_transactions_cache = transactions_by_order[order.id]
        return super().to_representation(orders)


class PurchaseOrderSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    created_by_email = serializers.SerializerMethodField()
    lines = PurchaseOrderLineSerializer(many=True, read_only=True)
    cancelled_by_email = serializers.EmailField(source="cancelled_by.email", read_only=True)
    approved_by_email = serializers.EmailField(source="approved_by.email", read_only=True)
    rejected_by_email = serializers.EmailField(source="rejected_by.email", read_only=True)
    item_count = serializers.SerializerMethodField()
    total_quantity_ordered = serializers.SerializerMethodField()
    total_quantity_received = serializers.SerializerMethodField()
    order_total = serializers.SerializerMethodField()
    ordered_total = serializers.SerializerMethodField()
    actual_received_total = serializers.SerializerMethodField()
    receipt_history = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        list_serializer_class = PurchaseOrderListSerializer
        fields = (
            "id",
            "order_no",
            "supplier",
            "supplier_name",
            "status",
            "expected_at",
            "notes",
            "created_by",
            "created_by_email",
            "submitted_at",
            "approved_by",
            "approved_by_email",
            "approved_at",
            "rejected_by",
            "rejected_by_email",
            "rejected_at",
            "rejection_reason",
            "received_at",
            "cancelled_at",
            "cancelled_by",
            "cancelled_by_email",
            "cancellation_reason",
            "created_at",
            "updated_at",
            "lines",
            "item_count",
            "total_quantity_ordered",
            "total_quantity_received",
            "order_total",
            "ordered_total",
            "actual_received_total",
            "receipt_history",
        )

    def get_created_by_email(self, obj):
        return obj.created_by.email if obj.created_by else None

    def get_item_count(self, obj):
        return len(obj.lines.all())

    def get_total_quantity_ordered(self, obj):
        return str(sum((line.qty_ordered for line in obj.lines.all()), Decimal("0")))

    def get_total_quantity_received(self, obj):
        return str(sum((line.qty_received for line in obj.lines.all()), Decimal("0")))

    def get_order_total(self, obj):
        total = sum(
            (line.qty_ordered * line.unit_cost for line in obj.lines.all()),
            Decimal("0"),
        )
        return f"{total:.2f}"

    def get_ordered_total(self, obj):
        return self.get_order_total(obj)

    def _receipt_transactions(self, obj):
        cached = getattr(obj, "_receipt_transactions_cache", None)
        if cached is not None:
            return cached
        cached = list(
            StockTransaction.objects.filter(
                type=StockTransactionType.PURCHASE,
                reference_type="purchase_order",
                reference_id=obj.id,
                qty_delta__gt=0,
            )
            .select_related("product", "performed_by")
            .order_by("created_at", "id")
        )
        obj._receipt_transactions_cache = cached
        return cached

    def get_actual_received_total(self, obj):
        total = sum(
            (
                transaction.qty_delta * transaction.unit_cost
                for transaction in self._receipt_transactions(obj)
                if transaction.unit_cost is not None
            ),
            Decimal("0"),
        )
        return f"{total:.2f}"

    def get_receipt_history(self, obj):
        return PurchaseOrderReceiptHistorySerializer(
            self._receipt_transactions(obj),
            many=True,
            context={"purchase_order_no": obj.order_no},
        ).data


class PurchaseOrderLineInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField(
        error_messages={
            "required": "Select a product.",
            "invalid": "Select a valid product.",
        }
    )
    qty_ordered = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        error_messages={
            "required": "Quantity is required.",
            "invalid": "Quantity must be a whole number greater than zero.",
            "max_decimal_places": "Quantity must be a whole number greater than zero.",
        },
    )
    unit_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        error_messages={
            "required": "Unit Cost is required.",
            "invalid": "Unit Cost must be greater than zero.",
            "max_decimal_places": "Unit Cost can have at most two decimal places.",
        },
    )

    def validate_product_id(self, value):
        product = Product.objects.filter(id=value).first()
        if product is None or not product.is_active:
            raise serializers.ValidationError("Select an active product.")
        return product

    def validate_qty_ordered(self, value):
        if value <= 0 or value != value.to_integral_value():
            raise serializers.ValidationError(
                "Quantity must be a whole number greater than zero."
            )
        return value

    def validate_unit_cost(self, value):
        if value <= 0:
            raise serializers.ValidationError("Unit Cost must be greater than zero.")
        return value


class PurchaseOrderCreateSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField(
        error_messages={
            "required": "Select a supplier.",
            "invalid": "Select a valid supplier.",
        }
    )
    expected_at = serializers.DateField(
        required=True,
        allow_null=False,
        error_messages={
            "required": "Select an expected delivery date.",
            "null": "Select an expected delivery date.",
            "invalid": "Select a valid expected delivery date.",
        },
    )
    notes = serializers.CharField(required=False, allow_blank=True, max_length=500)
    lines = PurchaseOrderLineInputSerializer(
        many=True,
        allow_empty=False,
        error_messages={
            "required": "Add at least one product before creating the order.",
            "empty": "Add at least one product before creating the order.",
        },
    )

    def validate_supplier_id(self, value):
        supplier = Supplier.objects.filter(id=value).first()
        if supplier is None or not supplier.is_active:
            raise serializers.ValidationError("Select an active supplier.")
        return supplier

    def validate_expected_at(self, value):
        if value < timezone.localdate():
            raise serializers.ValidationError(
                "Expected Date cannot be before the order date."
            )
        return value

    def validate_lines(self, value):
        product_ids = [line["product_id"].id for line in value]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError(
                "The same product cannot appear twice in one order."
            )
        return value


class PurchaseOrderReceiveLineSerializer(serializers.Serializer):
    line_id = serializers.UUIDField()
    qty_received = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        error_messages={
            "required": "Received quantity is required.",
            "invalid": "Received quantity must be a whole number greater than zero.",
            "max_decimal_places": "Received quantity must be a whole number greater than zero.",
        },
    )
    unit_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        error_messages={
            "invalid": "Unit Cost must be greater than zero.",
            "max_decimal_places": "Unit Cost can have at most two decimal places.",
        },
    )

    def validate_qty_received(self, value):
        if value <= 0 or value != value.to_integral_value():
            raise serializers.ValidationError(
                "Received quantity must be a whole number greater than zero."
            )
        return value

    def validate_unit_cost(self, value):
        if value <= 0:
            raise serializers.ValidationError("Unit Cost must be greater than zero.")
        return value


class PurchaseOrderReceiveSerializer(serializers.Serializer):
    lines = PurchaseOrderReceiveLineSerializer(many=True, allow_empty=False)
    idempotency_key = serializers.CharField(max_length=64, allow_blank=False)

    def validate_lines(self, value):
        line_ids = [line["line_id"] for line in value]
        if len(line_ids) != len(set(line_ids)):
            raise serializers.ValidationError(
                "The same order item cannot be received twice in one submission."
            )
        return value


class PurchaseOrderCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(
        allow_blank=False,
        max_length=500,
        error_messages={
            "required": "Enter a cancellation reason.",
            "blank": "Enter a cancellation reason.",
        },
    )


class PurchaseOrderRejectSerializer(serializers.Serializer):
    reason = serializers.CharField(
        allow_blank=False,
        max_length=500,
        error_messages={
            "required": "Enter a rejection reason.",
            "blank": "Enter a rejection reason.",
        },
    )


class StockTakeLineSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    counted_by_email = serializers.SerializerMethodField()

    class Meta:
        model = StockTakeLine
        fields = (
            "id",
            "product",
            "product_name",
            "product_sku",
            "system_qty_snapshot",
            "counted_qty",
            "variance_qty",
            "notes",
            "counted_by",
            "counted_by_email",
            "counted_at",
            "created_at",
            "updated_at",
        )

    def get_counted_by_email(self, obj):
        return obj.counted_by.email if obj.counted_by else None


class StockTakeSessionBaseSerializer(serializers.ModelSerializer):
    created_by_email = serializers.SerializerMethodField()
    completed_by_email = serializers.SerializerMethodField()
    reviewed_by_email = serializers.SerializerMethodField()
    remaining_line_count = serializers.SerializerMethodField()

    class Meta:
        model = StockTakeSession
        fields = (
            "id",
            "title",
            "notes",
            "status",
            "created_by",
            "created_by_email",
            "completed_by",
            "completed_by_email",
            "reviewed_by",
            "reviewed_by_email",
            "reviewed_at",
            "review_note",
            "line_count",
            "counted_line_count",
            "remaining_line_count",
            "total_expected_qty",
            "total_counted_qty",
            "total_variance_qty",
            "started_at",
            "completed_at",
            "updated_at",
        )

    def get_created_by_email(self, obj):
        return obj.created_by.email if obj.created_by else None

    def get_completed_by_email(self, obj):
        return obj.completed_by.email if obj.completed_by else None

    def get_reviewed_by_email(self, obj):
        return obj.reviewed_by.email if obj.reviewed_by else None

    def get_remaining_line_count(self, obj):
        return max((obj.line_count or 0) - (obj.counted_line_count or 0), 0)


class StockTakeSessionListSerializer(StockTakeSessionBaseSerializer):
    class Meta(StockTakeSessionBaseSerializer.Meta):
        pass


class StockTakeSessionSerializer(StockTakeSessionBaseSerializer):
    lines = StockTakeLineSerializer(many=True, read_only=True)

    class Meta(StockTakeSessionBaseSerializer.Meta):
        fields = StockTakeSessionBaseSerializer.Meta.fields + ("lines",)


class StockTakeSessionCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True)


class StockTakeLineUpsertSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    counted_qty = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0"))
    notes = serializers.CharField(required=False, allow_blank=True)
