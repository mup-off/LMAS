from django.db import transaction
from rest_framework import serializers

from masterdata.models import SupplierProduct, Warehouse

from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine, ShipmentNotice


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
                  "quantity_confirmed", "quantity_received", "quantity_outstanding"]
        read_only_fields = ["quantity_confirmed"]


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
    promised_lead_time_days = serializers.IntegerField(read_only=True)
    closed_by_username = serializers.CharField(source="closed_by.username", read_only=True, default=None)
    awaiting_inspection = serializers.SerializerMethodField()
    supplier_status_display = serializers.CharField(source="get_supplier_status_display", read_only=True)
    supplier_responded_by_username = serializers.CharField(source="supplier_responded_by.username", read_only=True,
                                                           default=None)
    shipment_notices = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_code", "supplier_name", "warehouse", "warehouse_code",
                  "status", "status_display", "order_date", "expected_date", "promised_lead_time_days", "notes",
                  "lines", "total_value", "awaiting_inspection", "created_by_username", "created_at",
                  "approved_by_username", "approved_at", "closed_by_username", "closed_at", "close_reason",
                  "supplier_status", "supplier_status_display", "sent_to_supplier_at", "supplier_responded_at",
                  "supplier_responded_by_username", "supplier_note", "proposed_delivery_date", "shipment_notices"]
        read_only_fields = ["number", "status", "order_date", "created_at", "approved_at", "closed_at",
                            "close_reason", "supplier_status", "sent_to_supplier_at", "supplier_responded_at",
                            "supplier_note", "proposed_delivery_date"]
        extra_kwargs = {"expected_date": {"required": False, "allow_null": True,
                                          "help_text": "Leave empty to use the supplier's promised lead time"}}

    def get_shipment_notices(self, po):
        return ShipmentNoticeSerializer(po.shipment_notices.all(), many=True).data

    def get_awaiting_inspection(self, po):
        return any(r.status == GoodsReceipt.Status.ARRIVED for r in po.receipts.all())

    def validate_expected_date(self, value):
        from django.utils import timezone
        if value and value < timezone.localdate():
            raise serializers.ValidationError("The expected delivery date cannot be in the past.")
        return value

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


class ShipmentNoticeLineSerializer(serializers.Serializer):
    po_line = serializers.IntegerField(source="po_line_id")
    product_sku = serializers.CharField(source="po_line.product.sku")
    quantity = serializers.IntegerField()


class ShipmentNoticeSerializer(serializers.ModelSerializer):
    lines = ShipmentNoticeLineSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    po_number = serializers.CharField(source="purchase_order.number", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = ShipmentNotice
        fields = ["id", "number", "purchase_order", "po_number", "status", "status_display", "dispatch_date",
                  "expected_arrival_date", "tracking_reference", "carrier", "notes", "lines",
                  "created_by_username", "created_at", "updated_at"]


class ArrivalSerializer(serializers.Serializer):
    arrival_date = serializers.DateField(required=False, help_text="Actual delivery date (default today)")
    delivery_note = serializers.CharField(required=False, allow_blank=True, default="")
    shipment_notice = serializers.PrimaryKeyRelatedField(
        queryset=ShipmentNotice.objects.all(), required=False, allow_null=True,
        help_text="The supplier's delivery notice for this delivery, if there is one")


class InspectLineSerializer(serializers.Serializer):
    line = serializers.IntegerField(help_text="Receipt line id")
    quantity_received = serializers.IntegerField(min_value=0, help_text="Counted at inspection")
    quantity_rejected = serializers.IntegerField(min_value=0, required=False, default=0)
    reject_reason = serializers.ChoiceField(choices=ReceiptLine.RejectReason.choices, required=False, allow_blank=True)
    lot_number = serializers.CharField(required=False, allow_blank=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    manufactured_date = serializers.DateField(required=False, allow_null=True)


class InspectSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    lines = InspectLineSerializer(many=True)


class CloseSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class ReceiptLineSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="po_line.product.sku", read_only=True)
    product_name = serializers.CharField(source="po_line.product.name", read_only=True)
    quantity_ordered = serializers.IntegerField(source="po_line.quantity_ordered", read_only=True)
    quantity_missing = serializers.IntegerField(read_only=True)
    quantity_notified = serializers.IntegerField(read_only=True)
    reject_reason_display = serializers.CharField(source="get_reject_reason_display", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    expiry_date = serializers.DateField(source="lot.expiry_date", read_only=True, default=None)

    class Meta:
        model = ReceiptLine
        fields = ["id", "po_line", "product_sku", "product_name", "quantity_ordered", "quantity_expected",
                  "quantity_notified", "quantity_received", "quantity_missing", "quantity_rejected", "reject_reason",
                  "reject_reason_display", "quantity_accepted", "lot", "lot_number", "expiry_date"]


class GoodsReceiptSerializer(serializers.ModelSerializer):
    lines = ReceiptLineSerializer(many=True, read_only=True)
    po_number = serializers.CharField(source="purchase_order.number", read_only=True)
    supplier_code = serializers.CharField(source="purchase_order.supplier.code", read_only=True)
    supplier_name = serializers.CharField(source="purchase_order.supplier.name", read_only=True)
    order_date = serializers.DateField(source="purchase_order.order_date", read_only=True)
    location_code = serializers.CharField(source="location.__str__", read_only=True)
    received_by_username = serializers.CharField(source="received_by.username", read_only=True)
    inspected_by_username = serializers.CharField(source="inspected_by.username", read_only=True, default=None)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    summary = serializers.SerializerMethodField(help_text="Ordered vs received: delay, missing, rejected, lead time")
    shipment_notice_number = serializers.CharField(source="shipment_notice.number", read_only=True, default=None)

    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "purchase_order", "po_number", "supplier_code", "supplier_name", "status",
                  "status_display", "order_date", "expected_date", "arrival_date", "delivery_note", "location",
                  "location_code", "received_at", "received_by_username", "inspected_at", "inspected_by_username",
                  "inspection_notes", "shipment_notice", "shipment_notice_number", "summary", "lines"]

    def get_summary(self, receipt):
        from .services import receipt_summary
        return receipt_summary(receipt)
