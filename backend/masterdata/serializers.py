from rest_framework import serializers

from .models import Customer, Location, Product, Supplier, SupplierProduct, Warehouse


class ProductSerializer(serializers.ModelSerializer):
    supplier_count = serializers.IntegerField(read_only=True, default=0,
                                              help_text="Active suppliers linked to the product")
    history_days = serializers.IntegerField(read_only=True, default=0,
                                            help_text="Days of demand history (the AI forecast needs about 8 weeks)")

    class Meta:
        model = Product
        fields = "__all__"

    def validate_sku(self, value):
        return value.strip().upper()


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"


class SupplierProductSerializer(serializers.ModelSerializer):
    supplier_code = serializers.CharField(source="supplier.code", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)

    class Meta:
        model = SupplierProduct
        fields = "__all__"


class WarehouseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Warehouse
        fields = "__all__"


class LocationSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)

    class Meta:
        model = Location
        fields = "__all__"


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = "__all__"
