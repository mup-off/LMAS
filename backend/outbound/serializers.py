from django.db import transaction
from rest_framework import serializers

from masterdata.models import Warehouse

from .models import PickLine, PickList, SalesOrder, Shipment, SOLine


class SOLineSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = SOLine
        fields = ["id", "product", "product_sku", "product_name", "quantity"]


class SalesOrderSerializer(serializers.ModelSerializer):
    lines = SOLineSerializer(many=True)
    customer_code = serializers.CharField(source="customer.code", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    warehouse = serializers.PrimaryKeyRelatedField(queryset=Warehouse.objects.all(), required=False)
    packed_by_username = serializers.CharField(source="packed_by.username", read_only=True, default=None)
    pick_list = serializers.SerializerMethodField()
    shipment = serializers.SerializerMethodField()

    class Meta:
        model = SalesOrder
        fields = ["id", "number", "customer", "customer_code", "customer_name", "warehouse", "priority", "status",
                  "status_display", "promised_date", "notes", "lines", "pick_list", "shipment",
                  "packages", "package_weight_kg", "packing_notes", "packed_by_username", "packed_at",
                  "created_by_username", "created_at"]
        read_only_fields = ["number", "status", "created_at", "packages", "package_weight_kg", "packing_notes",
                            "packed_at"]

    def get_pick_list(self, so):
        pl = next((p for p in so.pick_lists.all() if p.status != PickList.Status.CANCELLED), None)
        return {"id": pl.id, "number": pl.number, "status": pl.status} if pl else None

    def get_shipment(self, so):
        sh = getattr(so, "shipment", None)
        return {"id": sh.id, "number": sh.number, "status": sh.status} if sh else None

    def validate(self, attrs):
        if self.instance and self.instance.status != SalesOrder.Status.DRAFT:
            raise serializers.ValidationError("Only draft sales orders can be changed (use set priority instead).")
        lines = attrs.get("lines")
        if lines is not None:
            if not lines:
                raise serializers.ValidationError({"lines": "Add at least one product."})
            products = [line["product"].pk for line in lines]
            if len(products) != len(set(products)):
                raise serializers.ValidationError({"lines": "Each product can appear only once."})
        return attrs

    def _save_lines(self, so, lines):
        so.lines.all().delete()
        SOLine.objects.bulk_create(SOLine(sales_order=so, product=l["product"], quantity=l["quantity"]) for l in lines)

    @transaction.atomic
    def create(self, validated_data):
        lines = validated_data.pop("lines")
        validated_data.setdefault("warehouse", Warehouse.objects.filter(is_active=True).first())
        so = SalesOrder.objects.create(created_by=self.context["request"].user, **validated_data)
        self._save_lines(so, lines)
        return so

    @transaction.atomic
    def update(self, instance, validated_data):
        lines = validated_data.pop("lines", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()
        if lines is not None:
            self._save_lines(instance, lines)
        return instance


class PickLineSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    expiry_date = serializers.DateField(source="lot.expiry_date", read_only=True, default=None)
    location_code = serializers.CharField(source="from_location.code", read_only=True)
    picked_by_username = serializers.CharField(source="picked_by.username", read_only=True, default=None)

    class Meta:
        model = PickLine
        fields = ["id", "sequence", "product", "product_sku", "product_name", "lot", "lot_number", "expiry_date",
                  "from_location", "location_code", "quantity", "picked_by_username", "picked_at"]


class PickListSerializer(serializers.ModelSerializer):
    lines = PickLineSerializer(many=True, read_only=True)
    so_number = serializers.CharField(source="sales_order.number", read_only=True)
    customer_name = serializers.CharField(source="sales_order.customer.name", read_only=True)
    priority = serializers.CharField(source="sales_order.priority", read_only=True)
    promised_date = serializers.DateField(source="sales_order.promised_date", read_only=True)
    lines_total = serializers.SerializerMethodField()
    lines_picked = serializers.SerializerMethodField()

    class Meta:
        model = PickList
        fields = ["id", "number", "sales_order", "so_number", "customer_name", "priority", "promised_date",
                  "status", "method", "created_at", "completed_at", "lines_total", "lines_picked", "lines"]

    def get_lines_total(self, pl):
        return len(pl.lines.all())

    def get_lines_picked(self, pl):
        return sum(1 for line in pl.lines.all() if line.picked_at)


class PickRequestSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    scanned_code = serializers.CharField(required=False, allow_blank=True, default="",
                                         help_text="Lot QR code, e.g. LOT:L-000123")
    scanned_location = serializers.CharField(required=False, allow_blank=True, default="")


class ShipmentSerializer(serializers.ModelSerializer):
    so_number = serializers.CharField(source="sales_order.number", read_only=True)
    customer_name = serializers.CharField(source="sales_order.customer.name", read_only=True)
    customer_address = serializers.CharField(source="sales_order.customer.address", read_only=True)
    priority = serializers.CharField(source="sales_order.priority", read_only=True)
    lines = SOLineSerializer(source="sales_order.lines", many=True, read_only=True)
    days_late = serializers.IntegerField(read_only=True)
    is_late = serializers.BooleanField(read_only=True)
    dispatched_by_username = serializers.CharField(source="dispatched_by.username", read_only=True, default=None)
    lots = serializers.SerializerMethodField(help_text="Lots in this shipment (for customer questions)")

    class Meta:
        model = Shipment
        fields = ["id", "number", "sales_order", "so_number", "customer_name", "customer_address", "priority",
                  "status", "carrier", "tracking_number", "vehicle", "promised_date", "dispatched_at",
                  "dispatched_by_username", "delivered_date", "received_by_name", "days_late", "is_late",
                  "lines", "lots", "created_at"]
        read_only_fields = ["number", "status", "promised_date", "dispatched_at", "delivered_date",
                            "received_by_name", "created_at"]

    def get_lots(self, shipment):
        return _shipment_lots(shipment)


def _shipment_lots(shipment):
    lines = PickLine.objects.filter(pick_list__sales_order=shipment.sales_order,
                                    pick_list__status=PickList.Status.COMPLETED).select_related("product", "lot")
    return [{"product_sku": l.product.sku, "lot_number": l.lot.lot_number if l.lot else None,
             "expiry_date": l.lot.expiry_date if l.lot else None, "quantity": l.quantity} for l in lines]



class DeliverySerializer(serializers.Serializer):
    delivered_date = serializers.DateField()
    received_by_name = serializers.CharField(required=False, allow_blank=True, default="")


class PrioritySerializer(serializers.Serializer):
    priority = serializers.ChoiceField(choices=SalesOrder.Priority.choices)


class PackSerializer(serializers.Serializer):
    packages = serializers.IntegerField(min_value=1)
    package_weight_kg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    packing_notes = serializers.CharField(required=False, allow_blank=True, default="")
