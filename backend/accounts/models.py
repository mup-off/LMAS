from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        # Codes are stored in the database; the labels are what people see.
        ADMIN = "ADMIN", "Admin"
        MANAGER = "MANAGER", "Logistics Manager"
        STOREKEEPER = "STOREKEEPER", "Warehouse Staff"
        PROCUREMENT = "PROCUREMENT", "Procurement Officer"
        DISPATCHER = "DISPATCHER", "Dispatch Staff"
        SUPPLIER = "SUPPLIER", "Supplier (external)"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STOREKEEPER)
    phone = models.CharField(max_length=30, blank=True, help_text="Used for SMS on Critical alerts")
    supplier = models.ForeignKey(
        "masterdata.Supplier", on_delete=models.PROTECT, null=True, blank=True, related_name="portal_users",
        help_text="For Supplier accounts: the company this person works for (they only see its orders)")

    def save(self, *args, **kwargs):
        # Superusers always act as Admin; Admins can open the Django admin (master data screens).
        if self.is_superuser:
            self.role = self.Role.ADMIN
        if self.role == self.Role.ADMIN:
            self.is_staff = True
        super().save(*args, **kwargs)

    @property
    def is_internal(self):
        """Staff of the company (every role except external Supplier accounts)."""
        return self.role != self.Role.SUPPLIER

    def has_role(self, *roles):
        return self.is_superuser or self.role == self.Role.ADMIN or self.role in roles

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"
