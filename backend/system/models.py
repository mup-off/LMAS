from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class SystemSettings(models.Model):
    """System parameters managed by the Admin (a single row)."""

    # Service level per ABC class (plan Section 5.3)
    z_class_a = models.FloatField(default=2.05, help_text="Safety factor z for class A (98% service level)")
    z_class_b = models.FloatField(default=1.65, help_text="Safety factor z for class B (95%)")
    z_class_c = models.FloatField(default=1.28, help_text="Safety factor z for class C (90%)")

    # Costs used when a product has none of its own
    default_ordering_cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("50"), validators=[MinValueValidator(0)],
        help_text="S: cost of placing one purchase order")
    holding_cost_rate = models.FloatField(
        default=0.25, validators=[MinValueValidator(0)],
        help_text="Yearly holding cost as a share of unit cost (0.25 = 25%)")

    # Alert thresholds (plan Section 5.5)
    overstock_days = models.PositiveIntegerField(default=90, help_text="Days of cover above which stock is overstock")
    expiry_warning_days = models.PositiveIntegerField(default=30, help_text="Advisory alert for lots expiring within")
    escalation_hours = models.PositiveIntegerField(default=24, help_text="Unacknowledged Warning becomes Critical after")

    # Stock adjustments above this many units need a Manager's approval
    adjustment_approval_threshold = models.PositiveIntegerField(default=50)

    # Notification channels for Critical alerts
    notify_critical_email = models.BooleanField(default=True)
    notify_critical_sms = models.BooleanField(default=False)

    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")

    class Meta:
        verbose_name = verbose_name_plural = "system settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # always one row
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def z_for(self, abc_class):
        return {"A": self.z_class_a, "B": self.z_class_b}.get(abc_class, self.z_class_c)

    def __str__(self):
        return "System settings"


class AuditLog(models.Model):
    """Who did what, and when. Written by the API; read by the Admin."""

    class Action(models.TextChoices):
        LOGIN = "LOGIN", "Login"
        CREATE = "CREATE", "Create"
        UPDATE = "UPDATE", "Update"
        DELETE = "DELETE", "Delete"
        DEACTIVATE = "DEACTIVATE", "Deactivate"
        APPROVE = "APPROVE", "Approve"
        REJECT = "REJECT", "Reject"
        RUN = "RUN", "Run"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    action = models.CharField(max_length=12, choices=Action.choices)
    object_type = models.CharField(max_length=60, blank=True)
    object_id = models.CharField(max_length=40, blank=True)
    object_repr = models.CharField(max_length=200, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["object_type", "object_id"])]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.user} {self.action} {self.object_type} {self.object_repr}"
