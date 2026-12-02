from django.conf import settings
from django.db import models

from inbound.models import PurchaseOrder
from masterdata.models import Product, Supplier


class Recommendation(models.Model):
    """An AI replenishment recommendation.

    PROPOSED  created from the latest AI assessment (reorder point, risk class, inventory position)
    APPROVED  reviewed by the Logistics Manager (quantity may be adjusted)
    REJECTED  declined by the Logistics Manager
    ORDERED   turned into a purchase order by the Procurement Officer
    """

    class Status(models.TextChoices):
        PROPOSED = "PROPOSED", "Proposed"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        ORDERED = "ORDERED", "Ordered"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="recommendations")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="recommendations")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    suggested_quantity = models.PositiveIntegerField()
    approved_quantity = models.PositiveIntegerField(null=True, blank=True)
    reason = models.TextField()
    # Snapshot of the numbers behind the recommendation
    stock_on_hand = models.IntegerField()
    on_order = models.IntegerField(default=0)
    reserved = models.IntegerField(default=0)
    inventory_position = models.IntegerField()
    reorder_point = models.FloatField()
    safety_stock = models.FloatField()
    forecast_7d = models.FloatField(null=True, blank=True)
    lead_time_days = models.FloatField(null=True, blank=True)
    risk_class = models.CharField(max_length=10, blank=True)
    risk_probability = models.FloatField(null=True, blank=True, help_text="Probability of High risk")
    priority = models.FloatField(default=0, help_text="Higher = more urgent")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name="recommendations")
    ordered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    ordered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-priority", "-created_at"]

    @property
    def quantity(self):
        return self.approved_quantity or self.suggested_quantity

    def __str__(self):
        return f"{self.product.sku}: order {self.quantity} from {self.supplier.code} ({self.status})"
