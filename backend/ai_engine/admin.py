from django.contrib import admin

from .models import DemandHistory, Forecast, LeadTimeEstimate, ModelVersion, ReorderPolicy, RiskPrediction


@admin.register(ModelVersion)
class ModelVersionAdmin(admin.ModelAdmin):
    list_display = ["kind", "name", "algorithm", "registered_at", "is_active"]
    list_filter = ["kind", "is_active"]


@admin.register(DemandHistory)
class DemandHistoryAdmin(admin.ModelAdmin):
    list_display = ["product", "date", "quantity", "promotion_flag"]
    list_filter = ["promotion_flag"]
    search_fields = ["product__sku"]
    date_hierarchy = "date"


@admin.register(Forecast)
class ForecastAdmin(admin.ModelAdmin):
    list_display = ["product", "forecast_date", "predicted_demand", "p10", "p90", "model_version"]
    search_fields = ["product__sku"]


@admin.register(LeadTimeEstimate)
class LeadTimeEstimateAdmin(admin.ModelAdmin):
    list_display = ["supplier", "product", "order_date", "promised_lead_time_days",
                    "predicted_lead_time_days", "p90_lead_time_days"]


@admin.register(RiskPrediction)
class RiskPredictionAdmin(admin.ModelAdmin):
    list_display = ["product", "date", "risk_class", "model_version"]
    list_filter = ["risk_class"]


@admin.register(ReorderPolicy)
class ReorderPolicyAdmin(admin.ModelAdmin):
    list_display = ["product", "calculated_on", "method", "safety_stock", "reorder_point", "order_quantity"]
    list_filter = ["method"]
