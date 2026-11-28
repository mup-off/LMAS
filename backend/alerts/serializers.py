from rest_framework import serializers

from .models import Alert


class AlertSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True, default=None)
    acknowledged_by_username = serializers.CharField(source="acknowledged_by.username", read_only=True,
                                                     default=None)
    resolved_by_username = serializers.CharField(source="resolved_by.username", read_only=True, default=None)

    class Meta:
        model = Alert
        exclude = ["dedup_key"]
        read_only_fields = [f.name for f in Alert._meta.fields]
