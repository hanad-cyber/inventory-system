from django.contrib import admin

from .models import AIRecommendation


@admin.register(AIRecommendation)
class AIRecommendationAdmin(admin.ModelAdmin):
    list_display = ("type", "confidence", "status", "reviewed_by", "created_at")
    list_filter = ("type", "status")
