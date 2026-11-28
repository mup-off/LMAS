from django.db import models

from masterdata.models import Product, Supplier


class DemandHistory(models.Model):
    """Daily demand per product: the input for Model 1."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="demand_history")
    date = models.DateField()
    quantity = models.PositiveIntegerField(help_text="Units demanded on this day (actual_demand_qty)")
    promotion_flag = models.BooleanField(default=False)

    class Meta:
        unique_together = [("product", "date")]
        ordering = ["product", "date"]
        verbose_name_plural = "demand history"

    def __str__(self):
        return f"{self.product.sku} {self.date}: {self.quantity}"


class ModelVersion(models.Model):
    """A trained model file registered from ai_models/ (one active version per model kind)."""

    class Kind(models.TextChoices):
        DEMAND = "DEMAND", "Model 1: Demand forecasting"
        LEAD_TIME = "LEAD_TIME", "Model 2: Supplier lead time"
        RISK = "RISK", "Model 3: Inventory risk"
        POLICY = "POLICY", "Model 4: Inventory policy comparison"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    name = models.CharField(max_length=200)
    algorithm = models.CharField(max_length=100, blank=True)
    file_path = models.CharField(max_length=500, help_text="Relative to AI_MODELS_DIR")
    file_sha256 = models.CharField(max_length=64, blank=True)
    target = models.CharField(max_length=100, blank=True)
    features = models.JSONField(default=list)
    metadata = models.JSONField(default=dict, help_text="Full contents of the model's metadata JSON")
    registered_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "-registered_at"]

    def __str__(self):
        return f"{self.get_kind_display()} ({self.registered_at:%Y-%m-%d})"


class Forecast(models.Model):
    """Model 1 output: predicted demand for the 7 days after forecast_date."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="forecasts")
    forecast_date = models.DateField(help_text="Date of the latest demand used (the forecast covers the next 7 days)")
    horizon_days = models.PositiveSmallIntegerField(default=7)
    predicted_demand = models.FloatField(help_text="Total units over the horizon")
    p10 = models.FloatField(null=True, blank=True)
    p90 = models.FloatField(null=True, blank=True)
    model_version = models.ForeignKey(ModelVersion, on_delete=models.PROTECT, related_name="forecasts")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-forecast_date", "product"]
        unique_together = [("product", "forecast_date", "model_version")]

    @property
    def daily_demand(self):
        return self.predicted_demand / self.horizon_days


class LeadTimeEstimate(models.Model):
    """Model 2 output: predicted supplier lead time for an order placed on order_date."""

    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="lead_time_estimates")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="lead_time_estimates")
    order_date = models.DateField()
    promised_lead_time_days = models.FloatField()
    predicted_lead_time_days = models.FloatField()
    p90_lead_time_days = models.FloatField(null=True, blank=True)
    model_version = models.ForeignKey(ModelVersion, on_delete=models.PROTECT, related_name="lead_time_estimates")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-order_date"]


class RiskPrediction(models.Model):
    """Model 3 output: stockout risk class for a product on a date."""

    class RiskClass(models.TextChoices):
        HIGH = "High", "High"
        MEDIUM = "Medium", "Medium"
        LOW = "Low", "Low"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="risk_predictions")
    date = models.DateField()
    risk_class = models.CharField(max_length=10, choices=RiskClass.choices)
    probabilities = models.JSONField(default=dict, help_text='e.g. {"High": 0.8, "Medium": 0.15, "Low": 0.05}')
    features = models.JSONField(default=dict, help_text="Inputs given to the model (for traceability)")
    model_version = models.ForeignKey(ModelVersion, on_delete=models.PROTECT, related_name="risk_predictions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "product"]


class ReorderPolicy(models.Model):
    """Safety stock, reorder point and order quantity for a product (Section 5.3)."""

    class Method(models.TextChoices):
        FIXED = "FIXED", "Fixed"
        DYNAMIC = "DYNAMIC", "Dynamic (AI)"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reorder_policies")
    calculated_on = models.DateField()
    method = models.CharField(max_length=10, choices=Method.choices)
    avg_daily_demand = models.FloatField()
    demand_std = models.FloatField()
    avg_lead_time_days = models.FloatField()
    lead_time_std = models.FloatField()
    service_level_z = models.FloatField()
    safety_stock = models.FloatField()
    reorder_point = models.FloatField()
    order_quantity = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-calculated_on", "product"]
        verbose_name_plural = "reorder policies"
