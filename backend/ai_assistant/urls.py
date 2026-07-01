from django.urls import path

from .views import AIInsightsView, AnomalyCheckView, ReorderSuggestionView, ReportQueryView

urlpatterns = [
    path("ai/insights", AIInsightsView.as_view(), name="ai-insights"),
    path("ai/reorder-suggestions", ReorderSuggestionView.as_view(), name="ai-reorder-suggestions"),
    path("ai/anomaly-check", AnomalyCheckView.as_view(), name="ai-anomaly-check"),
    path("ai/report-query", ReportQueryView.as_view(), name="ai-report-query"),
]
