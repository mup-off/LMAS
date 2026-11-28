from rest_framework import serializers

from .models import DemandHistory, Forecast, LeadTimeEstimate, ModelVersion, ReorderPolicy, RiskPrediction


class ModelVersionSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = ModelVersion
        fields = ["id", "kind", "kind_display", "name", "algorithm", "file_path", "file_sha256", "target",
                  "features", "metadata", "registered_at", "is_active"]


class DemandHistorySerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)

    class Meta:
        model = DemandHistory
        fields = ["id", "product", "product_sku", "date", "quantity", "promotion_flag"]


class ForecastSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    daily_demand = serializers.FloatField(read_only=True)

    class Meta:
        model = Forecast
        fields = "__all__"


class LeadTimeEstimateSerializer(serializers.ModelSerializer):
    supplier_code = serializers.CharField(source="supplier.code", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)

    class Meta:
        model = LeadTimeEstimate
        fields = "__all__"


class RiskPredictionSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)

    class Meta:
        model = RiskPrediction
        fields = "__all__"


class ReorderPolicySerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)

    class Meta:
        model = ReorderPolicy
        fields = "__all__"


class PredictRequestSerializer(serializers.Serializer):
    rows = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=1000,
                                 help_text="One dict of raw feature values per prediction")


class AssessRequestSerializer(serializers.Serializer):
    product = serializers.IntegerField(required=False, help_text="Product id; omit to assess all active products")
    as_of = serializers.DateField(required=False, help_text="Defaults to each product's latest demand date")
