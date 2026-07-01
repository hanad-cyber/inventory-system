from decimal import Decimal

from rest_framework import serializers

from inventory.models import (
    AdjustmentRequest,
    PurchaseOrder,
    PurchaseOrderLine,
    StockTakeLine,
    StockTakeSession,
    StockTransaction,
)


class StockTransactionSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)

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
            "performed_by",
            "approved_by",
            "created_at",
        )


class PurchaseSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    reason = serializers.CharField(required=True, allow_blank=False, max_length=255)
    reference_no = serializers.CharField(required=False, allow_blank=True)


class IssueSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    reason = serializers.CharField(required=True, allow_blank=False, max_length=255)
    reference_no = serializers.CharField(required=False, allow_blank=True)


class AdjustmentCreateSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    delta_qty = serializers.DecimalField(max_digits=14, decimal_places=2)
    reason = serializers.CharField()

    def validate_delta_qty(self, value):
        if value == 0:
            raise serializers.ValidationError("delta_qty cannot be zero")
        return value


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
            "created_at",
            "updated_at",
        )

    def get_remaining_qty(self, obj):
        return max(obj.qty_ordered - obj.qty_received, Decimal("0"))


class PurchaseOrderSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    created_by_email = serializers.SerializerMethodField()
    lines = PurchaseOrderLineSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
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
            "received_at",
            "created_at",
            "updated_at",
            "lines",
        )

    def get_created_by_email(self, obj):
        return obj.created_by.email if obj.created_by else None


class PurchaseOrderLineInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    qty_ordered = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))


class PurchaseOrderCreateSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField()
    expected_at = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    lines = PurchaseOrderLineInputSerializer(many=True, allow_empty=False)


class PurchaseOrderReceiveLineSerializer(serializers.Serializer):
    line_id = serializers.UUIDField()
    qty_received = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False)


class PurchaseOrderReceiveSerializer(serializers.Serializer):
    lines = PurchaseOrderReceiveLineSerializer(many=True, allow_empty=False)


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
