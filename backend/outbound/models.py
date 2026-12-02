from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from inventory.models import Lot, StockMovement
from masterdata.models import Customer, Location, Product, Warehouse


class Numbered(models.Model):
    """Gives each row a readable number such as SO-000012 once it has an id."""

    PREFIX = ""
    number = models.CharField(max_length=20, unique=True, blank=True)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"{self.PREFIX}-{self.pk:06d}"
            super().save(update_fields=["number"])

    def __str__(self):
        return self.number or f"{self.PREFIX} (new)"


class SalesOrder(Numbered):
    PREFIX = "SO"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        ALLOCATED = "ALLOCATED", "Allocated (picking)"
        PICKED = "PICKED", "Picked (to pack)"
        PACKED = "PACKED", "Packed (ready to ship)"
        SHIPPED = "SHIPPED", "Shipped"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    class Priority(models.TextChoices):
        HIGH = "HIGH", "High"
        NORMAL = "NORMAL", "Normal"
        LOW = "LOW", "Low"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="sales_orders")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="sales_orders")
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    promised_date = models.DateField(help_text="Date promised to the customer")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    # Packing (Warehouse Staff, after picking)
    packages = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Number of cartons or pallets")
    package_weight_kg = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    packing_notes = models.CharField(max_length=200, blank=True)
    packed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                  related_name="+")
    packed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SOLine(models.Model):
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="so_lines")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        unique_together = [("sales_order", "product")]
        ordering = ["id"]


class PickList(Numbered):
    PREFIX = "PL"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, related_name="pick_lists")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)
    method = models.CharField(max_length=4, default="FEFO", help_text="FEFO, or FIFO when lots have no expiry")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class PickLine(models.Model):
    """Take `quantity` of `lot` from `from_location`. Confirmed by scanning the lot's QR code."""

    pick_list = models.ForeignKey(PickList, on_delete=models.CASCADE, related_name="lines")
    so_line = models.ForeignKey(SOLine, on_delete=models.PROTECT, related_name="pick_lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="pick_lines")
    from_location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    sequence = models.PositiveIntegerField(default=0, help_text="Walking order through the warehouse")
    picked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                  related_name="+")
    picked_at = models.DateTimeField(null=True, blank=True)
    movement = models.OneToOneField(StockMovement, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="pick_line")

    class Meta:
        ordering = ["sequence", "id"]

    @property
    def is_picked(self):
        return self.picked_at is not None


class Shipment(Numbered):
    PREFIX = "SH"

    class Status(models.TextChoices):
        CREATED = "CREATED", "Created"
        DISPATCHED = "DISPATCHED", "Dispatched"
        DELIVERED = "DELIVERED", "Delivered"

    sales_order = models.OneToOneField(SalesOrder, on_delete=models.PROTECT, related_name="shipment")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CREATED, db_index=True)
    carrier = models.CharField(max_length=100, blank=True)
    tracking_number = models.CharField(max_length=100, blank=True)
    vehicle = models.CharField(max_length=50, blank=True, help_text="Vehicle plate or driver")
    promised_date = models.DateField(help_text="Copied from the sales order")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    dispatched_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                      related_name="+")
    dispatched_at = models.DateTimeField(null=True, blank=True)
    delivered_date = models.DateField(null=True, blank=True, help_text="Actual delivery date")
    received_by_name = models.CharField(max_length=100, blank=True, help_text="Who signed for the goods")
    delivery_confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                              blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]

    @property
    def days_late(self):
        """Days past the promised date (delivered date, or today while still on the way). 0 if on time."""
        end = self.delivered_date or timezone.localdate()
        return max((end - self.promised_date).days, 0)

    @property
    def is_late(self):
        return self.days_late > 0
