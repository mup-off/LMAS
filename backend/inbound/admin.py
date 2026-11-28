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
    readonly_fields = ["po_line", "quantity", "lot", "movement"]


@admin.register(GoodsReceipt)
class GoodsReceiptAdmin(admin.ModelAdmin):
    list_display = ["number", "purchase_order", "received_at", "received_by"]
    inlines = [ReceiptLineInline]
