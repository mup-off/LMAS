from datetime import timedelta

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum

from inventory.models import Lot, StockMovement
from masterdata.models import Location, Product, Supplier, Warehouse


class PurchaseOrder(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        APPROVED = "APPROVED", "Approved (ordered)"
        PARTIAL = "PARTIAL", "Partially received"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    number = models.CharField(max_length=20, unique=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="purchase_orders")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    order_date = models.DateField(null=True, blank=True, help_text="Set when the PO is approved (sent to the supplier)")
    expected_date = models.DateField(null=True, blank=True, help_text="Order date + promised lead time")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"PO-{self.pk:06d}"
            super().save(update_fields=["number"])

    @property
    def total_value(self):
        return sum(line.quantity_ordered * line.unit_price for line in self.lines.all())

    def update_status(self):
        lines = list(self.lines.all())
        if self.status in (self.Status.DRAFT, self.Status.CANCELLED) or not lines:
            return
        if all(line.quantity_received >= line.quantity_ordered for line in lines):
            self.status = self.Status.RECEIVED
        elif any(line.quantity_received > 0 for line in lines):
            self.status = self.Status.PARTIAL
        self.save(update_fields=["status"])

    def expected_from_lead_times(self):
        days = [sp.promised_lead_time_days for sp in
                self.supplier.products.filter(product__in=[line.product_id for line in self.lines.all()])]
        return self.order_date + timedelta(days=max(days)) if days and self.order_date else None

    def __str__(self):
        return self.number or "PO (new)"


class POLine(models.Model):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="po_lines")
    quantity_ordered = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        unique_together = [("purchase_order", "product")]
        ordering = ["id"]

    @property
    def quantity_received(self):
        if hasattr(self, "_received"):
            return self._received
        return self.receipt_lines.aggregate(q=Sum("quantity"))["q"] or 0

    @property
    def quantity_outstanding(self):
        return max(self.quantity_ordered - self.quantity_received, 0)

    def __str__(self):
        return f"{self.purchase_order} · {self.product.sku}"


class GoodsReceipt(models.Model):
    """One delivery from the supplier (a PO can have several: partial receipts)."""

    number = models.CharField(max_length=20, unique=True, blank=True)
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+",
                                 help_text="Receiving dock the goods were placed in")
    received_at = models.DateTimeField(auto_now_add=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    delivery_note = models.CharField(max_length=100, blank=True, help_text="Supplier's delivery note number")

    class Meta:
        ordering = ["-received_at"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"GRN-{self.pk:06d}"
            super().save(update_fields=["number"])

    @property
    def lead_time_days(self):
        """Actual supplier lead time (training data for Model 2)."""
        po = self.purchase_order
        return (self.received_at.date() - po.order_date).days if po.order_date else None

    def __str__(self):
        return self.number


class ReceiptLine(models.Model):
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name="lines")
    po_line = models.ForeignKey(POLine, on_delete=models.PROTECT, related_name="receipt_lines")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="receipt_lines")
    movement = models.OneToOneField(StockMovement, on_delete=models.PROTECT, related_name="receipt_line")

    class Meta:
        ordering = ["id"]
