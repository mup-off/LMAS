"""Inbound: purchase orders, and goods receipts in two steps (arrival, then inspection)."""
from datetime import timedelta

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from inventory.models import Lot, StockMovement
from masterdata.models import Location, Product, Supplier, Warehouse


class PurchaseOrder(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        APPROVED = "APPROVED", "Approved (ordered)"
        PARTIAL = "PARTIAL", "Partially received"
        RECEIVED = "RECEIVED", "Received"
        CLOSED = "CLOSED", "Closed short"
        CANCELLED = "CANCELLED", "Cancelled"

    number = models.CharField(max_length=20, unique=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="purchase_orders")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    order_date = models.DateField(null=True, blank=True, help_text="Set when the PO is approved (sent to the supplier)")
    expected_date = models.DateField(
        null=True, blank=True,
        help_text="Expected delivery. Set by the Manager, or order date + the supplier's promised lead time")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                  related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    close_reason = models.TextField(blank=True)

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

    @property
    def promised_lead_time_days(self):
        """Longest promised lead time among the ordered products (the order arrives in one delivery)."""
        days = [sp.promised_lead_time_days for sp in
                self.supplier.products.filter(product__in=[line.product_id for line in self.lines.all()])]
        return max(days) if days else None

    def expected_from_lead_times(self):
        days = self.promised_lead_time_days
        return self.order_date + timedelta(days=days) if days is not None and self.order_date else None

    def update_status(self):
        lines = list(self.lines.all())
        if self.status in (self.Status.DRAFT, self.Status.CANCELLED, self.Status.CLOSED) or not lines:
            return
        if all(line.quantity_received >= line.quantity_ordered for line in lines):
            self.status = self.Status.RECEIVED
        elif any(line.quantity_received > 0 for line in lines):
            self.status = self.Status.PARTIAL
        self.save(update_fields=["status"])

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
        """Units accepted into stock (rejected and missing units stay outstanding)."""
        return self.receipt_lines.filter(receipt__status=GoodsReceipt.Status.ACCEPTED).aggregate(
            q=Sum("quantity_accepted"))["q"] or 0

    @property
    def quantity_outstanding(self):
        if self.purchase_order.status in (PurchaseOrder.Status.CLOSED, PurchaseOrder.Status.CANCELLED):
            return 0
        return max(self.quantity_ordered - self.quantity_received, 0)

    def __str__(self):
        return f"{self.purchase_order} · {self.product.sku}"


class GoodsReceipt(models.Model):
    """One delivery from the supplier, recorded in two steps.

    1. ARRIVED: warehouse staff record that the delivery arrived (date, delivery note). Stock is unchanged.
    2. ACCEPTED: after inspection, staff confirm counted, rejected and accepted quantities per line.
       Only accepted units are added to stock (RECEIVE movements into the receiving dock).
    """

    class Status(models.TextChoices):
        ARRIVED = "ARRIVED", "Arrived, awaiting inspection"
        ACCEPTED = "ACCEPTED", "Inspected and accepted"

    number = models.CharField(max_length=20, unique=True, blank=True)
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ARRIVED, db_index=True)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+",
                                 help_text="Receiving dock the goods were placed in")
    arrival_date = models.DateField(default=timezone.localdate, help_text="Actual delivery date")
    expected_date = models.DateField(null=True, blank=True, help_text="The PO's expected date at arrival")
    delivery_note = models.CharField(max_length=100, blank=True, help_text="Supplier's delivery note number")
    received_at = models.DateTimeField(auto_now_add=True, help_text="When the arrival was recorded")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    inspected_at = models.DateTimeField(null=True, blank=True)
    inspected_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="+")
    inspection_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-arrival_date", "-received_at"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"GRN-{self.pk:06d}"
            super().save(update_fields=["number"])

    @property
    def lead_time_days(self):
        """Actual supplier lead time: order date to arrival (training data for Model 2)."""
        po = self.purchase_order
        return (self.arrival_date - po.order_date).days if po.order_date else None

    @property
    def delay_days(self):
        """Days late against the expected date (negative = early, 0 = on time)."""
        return (self.arrival_date - self.expected_date).days if self.expected_date else None

    def __str__(self):
        return self.number


class ReceiptLine(models.Model):
    """Expected vs counted vs rejected vs accepted, for one PO line in one delivery."""

    class RejectReason(models.TextChoices):
        DAMAGED = "DAMAGED", "Damaged"
        WRONG_ITEM = "WRONG_ITEM", "Wrong item"
        EXPIRED = "EXPIRED", "Expired or short shelf life"
        QUALITY = "QUALITY", "Failed quality check"
        OTHER = "OTHER", "Other"

    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name="lines")
    po_line = models.ForeignKey(POLine, on_delete=models.PROTECT, related_name="receipt_lines")
    quantity_expected = models.PositiveIntegerField(default=0, help_text="Outstanding on the PO when it arrived")
    quantity_received = models.PositiveIntegerField(null=True, blank=True, help_text="Counted at inspection")
    quantity_rejected = models.PositiveIntegerField(default=0)
    reject_reason = models.CharField(max_length=12, choices=RejectReason.choices, blank=True)
    quantity_accepted = models.PositiveIntegerField(default=0, help_text="Received minus rejected; added to stock")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="receipt_lines")
    movement = models.OneToOneField(StockMovement, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="receipt_line")

    class Meta:
        ordering = ["id"]

    @property
    def quantity_missing(self):
        """Expected but not delivered (None until inspected)."""
        if self.quantity_received is None:
            return None
        return max(self.quantity_expected - self.quantity_received, 0)
