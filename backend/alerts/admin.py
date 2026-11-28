from django.contrib import admin

from .models import Alert


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ["created_at", "tier", "kind", "product", "priority_score", "status"]
    list_filter = ["tier", "kind", "status"]
    search_fields = ["message", "product__sku"]
