from django.contrib import admin

from .models import PickLine, PickList, SalesOrder, Shipment, SOLine


class SOLineInline(admin.TabularInline):
    model = SOLine
    extra = 0


@admin.register(SalesOrder)
class SalesOrderAdmin(admin.ModelAdmin):
    list_display = ["number", "customer", "priority", "status", "promised_date", "created_by"]
    list_filter = ["status", "priority"]
    search_fields = ["number", "customer__name"]
    inlines = [SOLineInline]


class PickLineInline(admin.TabularInline):
    model = PickLine
    extra = 0


@admin.register(PickList)
class PickListAdmin(admin.ModelAdmin):
    list_display = ["number", "sales_order", "status", "method", "created_at"]
    inlines = [PickLineInline]


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = ["number", "sales_order", "status", "carrier", "promised_date", "delivered_date"]
    list_filter = ["status"]
