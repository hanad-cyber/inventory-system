from django.urls import path

from .views import (
    DiscountApprovalCreateView,
    ReceiptView,
    ReturnCreateView,
    SaleCreateView,
    ShiftCloseView,
    ShiftOpenView,
    ShiftStatusView,
    ShiftSummaryView,
)

urlpatterns = [
    path("pos/shift/open", ShiftOpenView.as_view(), name="pos-shift-open"),
    path("pos/shift/close", ShiftCloseView.as_view(), name="pos-shift-close"),
    path("pos/shift/status", ShiftStatusView.as_view(), name="pos-shift-status"),
    path("pos/sales", SaleCreateView.as_view(), name="pos-sales"),
    path("pos/discount-approvals", DiscountApprovalCreateView.as_view(), name="pos-discount-approvals"),
    path("pos/returns", ReturnCreateView.as_view(), name="pos-returns"),
    path("pos/receipts/<uuid:sale_id>", ReceiptView.as_view(), name="pos-receipt"),
    path("pos/shifts/today", ShiftSummaryView.as_view(), name="pos-shifts-today"),
]
