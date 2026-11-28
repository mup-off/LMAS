from django.contrib import admin

from .models import Customer, Location, Product, Supplier, SupplierProduct, Warehouse


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["sku", "name", "category", "abc_class", "unit_cost", "is_active"]
    list_filter = ["category", "abc_class", "is_active"]
    search_fields = ["sku", "name"]


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "email", "phone", "is_active"]
    search_fields = ["code", "name"]


@admin.register(SupplierProduct)
class SupplierProductAdmin(admin.ModelAdmin):
    list_display = ["supplier", "product", "unit_price", "min_order_qty", "promised_lead_time_days", "is_preferred"]
    list_filter = ["supplier", "is_preferred"]


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "is_active"]


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ["code", "warehouse", "kind", "zone", "aisle", "bin", "is_active"]
    list_filter = ["warehouse", "kind"]


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "phone", "is_active"]
    search_fields = ["code", "name"]
