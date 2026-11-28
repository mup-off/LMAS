from django.contrib import admin

from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine


class POLineInline(admin.TabularInline):
    model = POLine
    extra = 0


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ["number", "supplier", "status", "order_date", "expected_date", "created_by"]
    list_filter = ["status", "supplier"]
    search_fields = ["number"]
    inlines = [POLineInline]


class ReceiptLineInline(admin.TabularInline):
    model = ReceiptLine
    extra = 0
    readonly_fields = ["po_line", "quantity_expected", "quantity_received", "quantity_rejected", "reject_reason",
                       "quantity_accepted", "lot", "movement"]


@admin.register(GoodsReceipt)
class GoodsReceiptAdmin(admin.ModelAdmin):
    list_display = ["number", "purchase_order", "status", "arrival_date", "expected_date", "received_by", "inspected_by"]
    list_filter = ["status"]
    inlines = [ReceiptLineInline]
