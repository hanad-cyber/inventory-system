from django.urls import path

from .views import CashierAnalyticsView, DashboardAnalyticsView

urlpatterns = [
    path("analytics/dashboard", DashboardAnalyticsView.as_view(), name="analytics-dashboard"),
    path("analytics/cashier", CashierAnalyticsView.as_view(), name="analytics-cashier"),
]
