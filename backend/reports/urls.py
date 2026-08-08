from django.urls import path

from .views import (
    DailyAdminSummaryPdfView,
    DailyAdminSummaryView,
    MovementsReportPreviewView,
    MovementsReportView,
    ReturnsReportPreviewView,
    ReturnsReportView,
    SalesReportPreviewView,
    SalesReportView,
    StockOnHandReportPreviewView,
    StockOnHandReportView,
)

urlpatterns = [
    path("reports/daily-admin-summary/", DailyAdminSummaryView.as_view(), name="reports-daily-admin-summary"),
    path("reports/daily-admin-summary/pdf/", DailyAdminSummaryPdfView.as_view(), name="reports-daily-admin-summary-pdf"),
    path("reports/stock-on-hand", StockOnHandReportView.as_view(), name="reports-stock-on-hand"),
    path("reports/stock-on-hand/preview", StockOnHandReportPreviewView.as_view(), name="reports-stock-on-hand-preview"),
    path("reports/movements", MovementsReportView.as_view(), name="reports-movements"),
    path("reports/movements/preview", MovementsReportPreviewView.as_view(), name="reports-movements-preview"),
    path("reports/sales", SalesReportView.as_view(), name="reports-sales"),
    path("reports/sales/preview", SalesReportPreviewView.as_view(), name="reports-sales-preview"),
    path("reports/returns", ReturnsReportView.as_view(), name="reports-returns"),
    path("reports/returns/preview", ReturnsReportPreviewView.as_view(), name="reports-returns-preview"),
]
