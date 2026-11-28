from django.db import transaction
from rest_framework import serializers

from masterdata.models import SupplierProduct, Warehouse

from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine


class POLineSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    quantity_received = serializers.IntegerField(read_only=True)
    quantity_outstanding = serializers.IntegerField(read_only=True)
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)

    class Meta:
        model = POLine
        fields = ["id", "product", "product_sku", "product_name", "quantity_ordered", "unit_price",
                  "quantity_received", "quantity_outstanding"]


class PurchaseOrderSerializer(serializers.ModelSerializer):
    lines = POLineSerializer(many=True)
    supplier_code = serializers.CharField(source="supplier.code", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    total_value = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    warehouse = serializers.PrimaryKeyRelatedField(queryset=Warehouse.objects.all(), required=False)

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_code", "supplier_name", "warehouse", "warehouse_code",
                  "status", "status_display", "order_date", "expected_date", "notes", "lines", "total_value",
                  "created_by_username", "created_at", "approved_by_username", "approved_at"]
        read_only_fields = ["number", "status", "order_date", "expected_date", "created_at", "approved_at"]

    def validate(self, attrs):
        if self.instance and self.instance.status != PurchaseOrder.Status.DRAFT:
            raise serializers.ValidationError("Only draft purchase orders can be changed.")
        supplier = attrs.get("supplier") or (self.instance and self.instance.supplier)
        lines = attrs.get("lines")
        if lines is not None:
            if not lines:
                raise serializers.ValidationError({"lines": "Add at least one product."})
            products = [line["product"].pk for line in lines]
            if len(products) != len(set(products)):
                raise serializers.ValidationError({"lines": "Each product can appear only once."})
            offers = {sp.product_id: sp for sp in SupplierProduct.objects.filter(supplier=supplier, product__in=products)}
            for line in lines:
                offer = offers.get(line["product"].pk)
                if offer is None:
                    raise serializers.ValidationError(
                        {"lines": f"{supplier.code} does not supply {line['product'].sku}."})
                if line["quantity_ordered"] < offer.min_order_qty:
                    raise serializers.ValidationError(
                        {"lines": f"{line['product'].sku}: minimum order quantity is {offer.min_order_qty}."})
                line.setdefault("unit_price", offer.unit_price)
        return attrs

    def _save_lines(self, po, lines):
        po.lines.all().delete()
        POLine.objects.bulk_create(
            POLine(purchase_order=po, product=line["product"], quantity_ordered=line["quantity_ordered"],
                   unit_price=line["unit_price"]) for line in lines)

    @transaction.atomic
    def create(self, validated_data):
        lines = validated_data.pop("lines")
        validated_data.setdefault("warehouse", Warehouse.objects.filter(is_active=True).first())
        po = PurchaseOrder.objects.create(created_by=self.context["request"].user, **validated_data)
        self._save_lines(po, lines)
        return po

    @transaction.atomic
    def update(self, instance, validated_data):
        lines = validated_data.pop("lines", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()
        if lines is not None:
            self._save_lines(instance, lines)
        return instance


class ReceiveLineSerializer(serializers.Serializer):
    po_line = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=0)
    lot_number = serializers.CharField(required=False, allow_blank=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    manufactured_date = serializers.DateField(required=False, allow_null=True)


class ReceiveSerializer(serializers.Serializer):
    delivery_note = serializers.CharField(required=False, allow_blank=True, default="")
    lines = ReceiveLineSerializer(many=True)


class ReceiptLineSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="po_line.product.sku", read_only=True)
    product_name = serializers.CharField(source="po_line.product.name", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True)
    expiry_date = serializers.DateField(source="lot.expiry_date", read_only=True)

    class Meta:
        model = ReceiptLine
        fields = ["id", "po_line", "product_sku", "product_name", "quantity", "lot", "lot_number", "expiry_date"]


class GoodsReceiptSerializer(serializers.ModelSerializer):
    lines = ReceiptLineSerializer(many=True, read_only=True)
    po_number = serializers.CharField(source="purchase_order.number", read_only=True)
    supplier_code = serializers.CharField(source="purchase_order.supplier.code", read_only=True)
    location_code = serializers.CharField(source="location.__str__", read_only=True)
    received_by_username = serializers.CharField(source="received_by.username", read_only=True)
    lead_time_days = serializers.IntegerField(read_only=True)

    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "purchase_order", "po_number", "supplier_code", "location", "location_code",
                  "received_at", "received_by_username", "delivery_note", "lead_time_days", "lines"]
