from django.contrib import admin

from .models import Recommendation


@admin.register(Recommendation)
class RecommendationAdmin(admin.ModelAdmin):
    list_display = ["product", "supplier", "status", "suggested_quantity", "approved_quantity", "risk_class",
                    "priority", "created_at", "purchase_order"]
    list_filter = ["status", "risk_class"]
