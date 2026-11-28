from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class TimeStamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Product(TimeStamped):
    class ABCClass(models.TextChoices):
        A = "A", "A (high value, 98% service level)"
        B = "B", "B (95% service level)"
        C = "C", "C (90% service level)"

    sku = models.CharField(
        max_length=50, unique=True,
        help_text="Also used as product_id when calling the AI models",
    )
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=100, help_text="Used as product_category by the AI models")
    unit = models.CharField(max_length=20, default="unit")
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"),
                                    validators=[MinValueValidator(0)])
    holding_cost_per_year = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(0)],
        help_text="H: cost of holding one unit for one year",
    )
    ordering_cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(0)],
        help_text="S: fixed cost of placing one purchase order",
    )
    shelf_life_days = models.PositiveIntegerField(null=True, blank=True)
    abc_class = models.CharField(max_length=1, choices=ABCClass.choices, default=ABCClass.C)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sku"]

    def __str__(self):
        return f"{self.sku} - {self.name}"


class Supplier(TimeStamped):
    code = models.CharField(max_length=50, unique=True,
                            help_text="Used as supplier_id when calling the AI models")
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class SupplierProduct(TimeStamped):
    """What a supplier sells, at what price, minimum order quantity and promised lead time."""

    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="products")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="suppliers")
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    min_order_qty = models.PositiveIntegerField(default=1)
    promised_lead_time_days = models.PositiveIntegerField(
        help_text="Lead time the supplier promises (expected_supplier_lead_time_days)",
    )
    is_preferred = models.BooleanField(default=False)

    class Meta:
        unique_together = [("supplier", "product")]
        ordering = ["product__sku", "supplier__code"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # A product has at most one preferred supplier: marking this one clears the others.
        if self.is_preferred:
            (SupplierProduct.objects.filter(product_id=self.product_id, is_preferred=True)
             .exclude(pk=self.pk).update(is_preferred=False))

    def __str__(self):
        return f"{self.supplier.code} -> {self.product.sku}"


class Warehouse(TimeStamped):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Location(TimeStamped):
    """A storage place inside a warehouse: zone, aisle and bin."""

    class Kind(models.TextChoices):
        RECEIVING = "RECEIVING", "Receiving dock"
        STORAGE = "STORAGE", "Storage bin"
        STAGING = "STAGING", "Dispatch staging"

    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name="locations")
    code = models.CharField(max_length=50, help_text="e.g. A-01-03")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.STORAGE)
    zone = models.CharField(max_length=20, blank=True)
    aisle = models.CharField(max_length=20, blank=True)
    bin = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [("warehouse", "code")]
        ordering = ["warehouse__code", "code"]

    def __str__(self):
        return f"{self.warehouse.code}/{self.code}"


class Customer(TimeStamped):
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"
