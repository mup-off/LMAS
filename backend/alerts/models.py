from django.conf import settings
from django.db import models

from masterdata.models import Product


class Alert(models.Model):
    """An alert raised by the decision engine (Section 5.5 of the plan)."""

    class Tier(models.TextChoices):
        CRITICAL = "CRITICAL", "Critical"
        WARNING = "WARNING", "Warning"
        ADVISORY = "ADVISORY", "Advisory"

    class Kind(models.TextChoices):
        STOCKOUT_RISK = "STOCKOUT_RISK", "Stockout risk"
        BELOW_SAFETY_STOCK = "BELOW_SAFETY_STOCK", "Below safety stock"
        REORDER_POINT = "REORDER_POINT", "At or below reorder point"
        SUPPLIER_DELAY = "SUPPLIER_DELAY", "Supplier delay"
        SHIPMENT_LATE = "SHIPMENT_LATE", "Shipment late"
        OVERSTOCK = "OVERSTOCK", "Overstock"
        SLOW_MOVING = "SLOW_MOVING", "Slow-moving stock"
        EXPIRING_LOT = "EXPIRING_LOT", "Lot expiring soon"
        FORECAST_ERROR = "FORECAST_ERROR", "Forecast error rising"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        ACKNOWLEDGED = "ACKNOWLEDGED", "Acknowledged"
        RESOLVED = "RESOLVED", "Resolved"

    tier = models.CharField(max_length=10, choices=Tier.choices)
    kind = models.CharField(max_length=30, choices=Kind.choices)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name="alerts")
    related_reference = models.CharField(max_length=100, blank=True, help_text="e.g. PO or shipment number")
    message = models.TextField()
    recommended_action = models.TextField(blank=True)
    action_payload = models.JSONField(default=dict, blank=True,
                                      help_text="Data for one-click actions, e.g. a draft purchase order")
    priority_score = models.FloatField(default=0, db_index=True)
    dedup_key = models.CharField(max_length=200, db_index=True,
                                 help_text="Same key = same problem; open duplicates are merged")
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.OPEN, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                        blank=True, related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-priority_score", "-created_at"]

    def __str__(self):
        return f"[{self.tier}] {self.get_kind_display()}: {self.message[:60]}"
