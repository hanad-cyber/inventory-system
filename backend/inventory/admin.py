from django.contrib import admin

from .models import (
    AdjustmentRequest,
    AuditEvent,
    InventoryBalance,
    PurchaseOrder,
    PurchaseOrderLine,
    StockTakeLine,
    StockTakeSession,
    StockTransaction,
)


@admin.register(InventoryBalance)
class InventoryBalanceAdmin(admin.ModelAdmin):
    list_display = ("product", "quantity_on_hand", "updated_at")
    search_fields = ("product__sku", "product__name")


@admin.register(StockTransaction)
class StockTransactionAdmin(admin.ModelAdmin):
    list_display = ("product", "type", "qty_delta", "performed_by", "created_at")
    list_filter = ("type",)
    search_fields = ("product__sku", "reference_type", "reason")


@admin.register(AdjustmentRequest)
class AdjustmentRequestAdmin(admin.ModelAdmin):
    list_display = ("product", "delta_qty", "status", "requested_by", "reviewed_by", "created_at")
    list_filter = ("status",)


class PurchaseOrderLineInline(admin.TabularInline):
    model = PurchaseOrderLine
    extra = 0
    readonly_fields = ("qty_received",)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ("order_no", "supplier", "status", "expected_at", "created_by", "created_at")
    list_filter = ("status", "supplier")
    search_fields = ("order_no", "supplier__name", "lines__product__sku", "lines__product__name")
    inlines = [PurchaseOrderLineInline]


@admin.register(StockTakeSession)
class StockTakeSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "created_by", "line_count", "counted_line_count", "started_at", "completed_at")
    list_filter = ("status",)
    search_fields = ("title", "notes", "created_by__email")


@admin.register(StockTakeLine)
class StockTakeLineAdmin(admin.ModelAdmin):
    list_display = ("session", "product", "system_qty_snapshot", "counted_qty", "variance_qty", "counted_by")
    search_fields = ("session__title", "product__sku", "product__name")


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("event_type", "entity_type", "actor", "created_at")
    search_fields = ("event_type", "entity_type")
