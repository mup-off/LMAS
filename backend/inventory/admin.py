from django.contrib import admin

from .models import AdjustmentRequest, Lot, StockMovement


@admin.register(Lot)
class LotAdmin(admin.ModelAdmin):
    list_display = ["lot_number", "product", "supplier", "expiry_date", "created_at"]
    search_fields = ["lot_number", "product__sku"]
    list_filter = ["supplier"]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    """Read-only in the admin: the ledger is append-only and changed only through the API."""

    list_display = ["created_at", "movement_type", "product", "lot", "from_location",
                    "to_location", "quantity", "reference", "user"]
    list_filter = ["movement_type"]
    search_fields = ["reference", "product__sku", "lot__lot_number"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AdjustmentRequest)
class AdjustmentRequestAdmin(admin.ModelAdmin):
    list_display = ["id", "product", "location", "direction", "quantity", "reason_code", "status",
                    "requested_by", "reviewed_by"]
    list_filter = ["status", "direction", "reason_code"]
