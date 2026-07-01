from django.contrib import admin

from .models import CashierShift, Payment, Return, Sale


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("receipt_no", "cashier", "status", "total", "paid_total", "created_at")
    list_filter = ("status",)
    search_fields = ("receipt_no", "cashier__email")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("sale", "method", "amount", "status", "created_at")
    list_filter = ("method", "status")


@admin.register(Return)
class ReturnAdmin(admin.ModelAdmin):
    list_display = ("sale", "cashier", "refund_total", "created_at")


@admin.register(CashierShift)
class CashierShiftAdmin(admin.ModelAdmin):
    list_display = ("cashier", "opened_at", "closed_at", "expected_total", "counted_total", "variance")
