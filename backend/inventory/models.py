from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from masterdata.models import Location, Product, Supplier


class Lot(models.Model):
    """A batch of one product, identified by a QR code on its label."""

    class Condition(models.TextChoices):
        GOOD = "GOOD", "Good"
        DAMAGED = "DAMAGED", "Damaged"
        QUARANTINE = "QUARANTINE", "Quarantined (on hold)"
        EXPIRED = "EXPIRED", "Expired"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="lots")
    lot_number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="lots")
    manufactured_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    condition = models.CharField(max_length=10, choices=Condition.choices, default=Condition.GOOD, db_index=True,
                                 help_text="Only GOOD lots can be allocated to customer orders")
    condition_note = models.CharField(max_length=200, blank=True)
    condition_updated_at = models.DateTimeField(null=True, blank=True)
    condition_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                             blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def qr_payload(self):
        """Text encoded in the lot's QR label (scanned to open the trace view)."""
        return f"LOT:{self.lot_number}"

    def __str__(self):
        return self.lot_number


class StockMovement(models.Model):
    """Append-only stock ledger. Stock on hand is always calculated from these rows.

    from_location is where stock leaves; to_location is where it arrives.
    """

    class Type(models.TextChoices):
        RECEIVE = "RECEIVE", "Receive (into receiving dock)"
        PUTAWAY = "PUTAWAY", "Put away (dock to bin)"
        TRANSFER = "TRANSFER", "Transfer (bin to bin)"
        PICK = "PICK", "Pick (bin to staging)"
        DISPATCH = "DISPATCH", "Dispatch (leaves the warehouse)"
        ADJUST = "ADJUST", "Adjustment"

    # Which of from/to each movement type needs: (needs_from, needs_to). None = either (ADJUST).
    LOCATION_RULES = {
        Type.RECEIVE: (False, True),
        Type.PUTAWAY: (True, True),
        Type.TRANSFER: (True, True),
        Type.PICK: (True, True),
        Type.DISPATCH: (True, False),
        Type.ADJUST: None,
    }

    movement_type = models.CharField(max_length=10, choices=Type.choices)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="movements")
    from_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True,
                                      related_name="outgoing_movements")
    to_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="incoming_movements")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    reference = models.CharField(max_length=100, blank=True,
                                 help_text="Source document, e.g. PO-0001, SO-0042, COUNT-2026-11")
    reason_code = models.CharField(max_length=50, blank=True, help_text="Required for adjustments")
    note = models.TextField(blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stock_movements")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["product", "created_at"]),
            models.Index(fields=["movement_type", "created_at"]),
        ]

    def clean(self):
        rule = self.LOCATION_RULES.get(self.movement_type)
        has_from, has_to = self.from_location_id is not None, self.to_location_id is not None
        if rule is None:  # ADJUST: exactly one side
            if has_from == has_to:
                raise ValidationError("An adjustment needs either from_location (decrease) "
                                      "or to_location (increase), not both.")
            if not self.reason_code:
                raise ValidationError({"reason_code": "A reason code is required for adjustments."})
        else:
            needs_from, needs_to = rule
            if needs_from != has_from:
                raise ValidationError({"from_location": f"{'Required' if needs_from else 'Not allowed'} "
                                                        f"for {self.movement_type}."})
            if needs_to != has_to:
                raise ValidationError({"to_location": f"{'Required' if needs_to else 'Not allowed'} "
                                                      f"for {self.movement_type}."})
        if has_from and has_to and self.from_location_id == self.to_location_id:
            raise ValidationError("from_location and to_location must be different.")
        if self.lot_id and self.lot.product_id != self.product_id:
            raise ValidationError({"lot": "This lot belongs to a different product."})

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Stock movements cannot be changed. Record a correcting movement instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Stock movements cannot be deleted. Record a correcting movement instead.")

    def __str__(self):
        return f"{self.movement_type} {self.quantity} x {self.product.sku}"


class AdjustmentRequest(models.Model):
    """A stock count correction. Small ones are applied at once; larger ones wait for a Manager.

    The threshold is SystemSettings.adjustment_approval_threshold.
    """

    class Direction(models.TextChoices):
        INCREASE = "INCREASE", "Increase (stock found)"
        DECREASE = "DECREASE", "Decrease (damage, loss, count)"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for approval"
        APPLIED = "APPLIED", "Applied"
        REJECTED = "REJECTED", "Rejected"

    REASONS = ["CYCLE_COUNT", "DAMAGED", "EXPIRED", "LOST", "FOUND", "OTHER"]

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="adjustment_requests")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="adjustment_requests")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="adjustment_requests")
    direction = models.CharField(max_length=10, choices=Direction.choices)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    reason_code = models.CharField(max_length=20)
    note = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    auto_approved = models.BooleanField(default=False, help_text="Below the approval threshold")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                    blank=True, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    movement = models.OneToOneField(StockMovement, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="adjustment_request")

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        sign = "+" if self.direction == self.Direction.INCREASE else "-"
        return f"ADJ-{self.pk} {sign}{self.quantity} x {self.product.sku}"
