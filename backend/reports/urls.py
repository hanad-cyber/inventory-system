from django.urls import path

from .views import MovementsReportView, ReturnsReportView, SalesReportView, StockOnHandReportView

urlpatterns = [
    path("reports/stock-on-hand", StockOnHandReportView.as_view(), name="reports-stock-on-hand"),
    path("reports/movements", MovementsReportView.as_view(), name="reports-movements"),
    path("reports/sales", SalesReportView.as_view(), name="reports-sales"),
    path("reports/returns", ReturnsReportView.as_view(), name="reports-returns"),
]
