"""Supplier portal API (/api/portal/). Only Supplier accounts (and the Admin) can use it, and every
query is limited to the supplier company of the signed-in account."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import HasRole
from inbound import services as inbound_services
from inbound import supplier_portal as sp
from inbound.models import GoodsReceipt, POLine, PurchaseOrder, ShipmentNotice
from inbound.serializers import ShipmentNoticeSerializer
from system import audit

SupplierOnly = HasRole.of(User.Role.SUPPLIER)  # Admin passes every role check


def own(qs, user, field="supplier"):
    """Limit a queryset to the user's supplier company (the Admin sees every supplier)."""
    if user.role == User.Role.SUPPLIER:
        return qs.filter(**{field: user.supplier_id}) if user.supplier_id else qs.none()
    return qs


def _error(exc):
    return Response({"detail": " ".join(exc.messages)}, status=400)


class PortalLineSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku")
    product_name = serializers.CharField(source="product.name")
    quantity_received = serializers.IntegerField(read_only=True)
    quantity_outstanding = serializers.IntegerField(read_only=True)
    quantity_to_notify = serializers.SerializerMethodField(help_text="Still to be announced in a delivery notice")

    class Meta:
        model = POLine
        fields = ["id", "product_sku", "product_name", "quantity_ordered", "unit_price", "quantity_confirmed",
                  "quantity_received", "quantity_outstanding", "quantity_to_notify"]

    def get_quantity_to_notify(self, line):
        return sp.notifiable_quantity(line)


class PortalReceiptSerializer(serializers.ModelSerializer):
    """What the warehouse found when the delivery arrived (shared with the supplier)."""

    summary = serializers.SerializerMethodField()
    shipment_notice_number = serializers.CharField(source="shipment_notice.number", read_only=True, default=None)

    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "status", "arrival_date", "expected_date", "shipment_notice_number", "summary"]

    def get_summary(self, receipt):
        return inbound_services.receipt_summary(receipt)


class PortalOrderSerializer(serializers.ModelSerializer):
    lines = PortalLineSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    supplier_status_display = serializers.CharField(source="get_supplier_status_display", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    deliver_to = serializers.SerializerMethodField()
    total_value = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    shipment_notices = ShipmentNoticeSerializer(many=True, read_only=True)
    receipts = PortalReceiptSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_name", "status", "status_display", "supplier_status",
                  "supplier_status_display", "order_date", "expected_date", "proposed_delivery_date",
                  "sent_to_supplier_at", "supplier_responded_at", "supplier_note", "deliver_to", "total_value",
                  "lines", "shipment_notices", "receipts"]

    def get_deliver_to(self, po):
        return ", ".join(filter(None, [po.warehouse.name, po.warehouse.address]))


class RespondSerializer(serializers.Serializer):
    accept = serializers.BooleanField()
    quantities = serializers.DictField(child=serializers.IntegerField(min_value=0), required=False,
                                       help_text="{po_line_id: confirmed quantity}; default = full quantity")
    proposed_delivery_date = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, default="")


class NoticeCreateSerializer(serializers.Serializer):
    dispatch_date = serializers.DateField()
    expected_arrival_date = serializers.DateField()
    quantities = serializers.DictField(child=serializers.IntegerField(min_value=0),
                                       help_text="{po_line_id: quantity being delivered}")
    tracking_reference = serializers.CharField(required=False, allow_blank=True, default="")
    carrier = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class NoticeUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ShipmentNotice.Status.choices, required=False)
    dispatch_date = serializers.DateField(required=False)
    expected_arrival_date = serializers.DateField(required=False)
    tracking_reference = serializers.CharField(required=False, allow_blank=True)
    carrier = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class PortalOrderViewSet(viewsets.ReadOnlyModelViewSet):
    """The supplier's purchase orders: respond to them and announce deliveries."""

    serializer_class = PortalOrderSerializer
    permission_classes = [SupplierOnly]
    filterset_fields = ["supplier_status", "status"]
    search_fields = ["number", "lines__product__sku"]

    def get_queryset(self):
        qs = (PurchaseOrder.objects.exclude(supplier_status=PurchaseOrder.SupplierStatus.NOT_SENT)
              .select_related("supplier", "warehouse")
              .prefetch_related(Prefetch("lines", queryset=POLine.objects.select_related("product")),
                                "shipment_notices__lines__po_line__product", "receipts"))
        return own(qs, self.request.user).distinct()

    @extend_schema(request=RespondSerializer, responses=PortalOrderSerializer)
    @action(detail=True, methods=["post"])
    def respond(self, request, pk=None):
        body = RespondSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        try:
            po = sp.respond(self.get_object(), request.user, d["accept"], d.get("quantities"),
                            d.get("proposed_delivery_date"), d["note"])
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.APPROVE if d["accept"] else audit.Action.REJECT, po,
                  {"supplier_response": po.supplier_status, "note": po.supplier_note,
                   "proposed_delivery_date": str(po.proposed_delivery_date or "")})
        return Response(self.get_serializer(self.get_queryset().get(pk=po.pk)).data)

    @extend_schema(request=NoticeCreateSerializer, responses=ShipmentNoticeSerializer)
    @action(detail=True, methods=["post"])
    def notices(self, request, pk=None):
        """Announce a delivery: dispatch date, expected arrival, quantities and tracking."""
        body = NoticeCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        try:
            notice = sp.create_notice(self.get_object(), request.user, d["dispatch_date"], d["expected_arrival_date"],
                                      d["quantities"], d["tracking_reference"], d["carrier"], d["notes"])
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.CREATE, notice, {"expected_arrival_date": str(notice.expected_arrival_date)})
        return Response(ShipmentNoticeSerializer(notice).data, status=201)


class PortalNoticeViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """The supplier's delivery notices. PATCH /{id}/update/ changes dates, tracking or status."""

    serializer_class = ShipmentNoticeSerializer
    permission_classes = [SupplierOnly]
    filterset_fields = ["status", "purchase_order"]

    def get_queryset(self):
        qs = ShipmentNotice.objects.select_related("purchase_order", "created_by").prefetch_related(
            "lines__po_line__product")
        return own(qs, self.request.user, "purchase_order__supplier")

    @extend_schema(request=NoticeUpdateSerializer, responses=ShipmentNoticeSerializer)
    @action(detail=True, methods=["post"], url_path="update")
    def update_notice(self, request, pk=None):
        body = NoticeUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            notice = sp.update_notice(self.get_object(), request.user, **body.validated_data)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.UPDATE, notice, {k: str(v) for k, v in body.validated_data.items()})
        return Response(self.get_serializer(notice).data)


class PortalPerformanceView(APIView):
    """The supplier's own delivery and response record (the same figures Procurement sees)."""

    permission_classes = [SupplierOnly]

    @extend_schema(responses=dict)
    def get(self, request):
        supplier = request.user.supplier
        if supplier is None:
            return Response({"detail": "This account is not linked to a supplier."}, status=400)
        delivery = next(iter(inbound_services.supplier_performance(supplier)), {})
        responses = sp.response_stats(supplier).get(supplier.pk, {})
        return Response({"supplier": supplier.pk, "supplier_code": supplier.code, "supplier_name": supplier.name,
                         **delivery, **responses})
