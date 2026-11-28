from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import HasRole
from masterdata.models import Supplier
from system import audit

from . import services
from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine
from .serializers import (
    ArrivalSerializer, CloseSerializer, GoodsReceiptSerializer, InspectSerializer, PurchaseOrderSerializer,
)

Role = User.Role
CanSeeInbound = HasRole.of(Role.MANAGER, Role.STOREKEEPER)
WarehouseStaff = HasRole.of(Role.STOREKEEPER)
Managers = HasRole.of(Role.MANAGER)


class ManagerWritesInboundRead(HasRole):
    """Managers (and Admin) create and change POs; Storekeepers can read them."""

    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return CanSeeInbound().has_permission(request, view)
        return bool(request.user and request.user.is_authenticated and request.user.has_role(Role.MANAGER))


def _error(exc):
    return Response({"detail": " ".join(exc.messages)}, status=400)


class PurchaseOrderViewSet(viewsets.ModelViewSet):
    """Purchase orders. Managers create, approve, cancel and close short; Storekeepers record arrivals."""

    serializer_class = PurchaseOrderSerializer
    permission_classes = [ManagerWritesInboundRead]
    filterset_fields = ["status", "supplier"]
    search_fields = ["number", "supplier__code", "supplier__name", "lines__product__sku"]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        qs = PurchaseOrder.objects.select_related(
            "supplier", "warehouse", "created_by", "approved_by", "closed_by").prefetch_related(
            Prefetch("lines", queryset=POLine.objects.select_related("product")), "receipts")
        # Storekeepers only need orders that are (or were) on their way.
        if not self.request.user.has_role(Role.MANAGER):
            qs = qs.exclude(status__in=[PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.CANCELLED])
        if self.request.query_params.get("awaiting_inspection") == "true":
            qs = qs.filter(receipts__status=GoodsReceipt.Status.ARRIVED)
        return qs.distinct()

    def perform_create(self, serializer):
        serializer.save()
        audit.log(self.request, audit.Action.CREATE, serializer.instance)

    def perform_update(self, serializer):
        serializer.save()
        audit.log(self.request, audit.Action.UPDATE, serializer.instance)

    def _run(self, request, fn, action_name, **kwargs):
        try:
            po = fn(self.get_object(), request.user, **kwargs)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, action_name, po, {"status": {"to": po.status}, **({"reason": kwargs["reason"]}
                                                                              if kwargs.get("reason") else {})})
        return Response(self.get_serializer(self.get_queryset().get(pk=po.pk)).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._run(request, services.approve, audit.Action.APPROVE)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._run(request, services.cancel, audit.Action.UPDATE)

    @extend_schema(request=CloseSerializer, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["post"], url_path="close-short")
    def close_short(self, request, pk=None):
        """Manager accepts that the outstanding (missing or rejected) quantity will not arrive."""
        body = CloseSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return self._run(request, services.close_short, audit.Action.UPDATE, reason=body.validated_data["reason"])

    @extend_schema(request=ArrivalSerializer, responses=GoodsReceiptSerializer)
    @action(detail=True, methods=["post"], permission_classes=[WarehouseStaff])
    def arrive(self, request, pk=None):
        """Step 1: record that the delivery arrived (actual date). Stock does not change until inspection."""
        body = ArrivalSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            receipt = services.record_arrival(self.get_object(), request.user, **body.validated_data)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.CREATE, receipt, {"arrival_date": str(receipt.arrival_date)})
        return Response(GoodsReceiptSerializer(receipt).data, status=201)


class GoodsReceiptViewSet(viewsets.ReadOnlyModelViewSet):
    """Deliveries. Storekeepers inspect arrived deliveries; accepted units go into stock."""

    serializer_class = GoodsReceiptSerializer
    permission_classes = [CanSeeInbound]
    filterset_fields = ["purchase_order", "status", "purchase_order__supplier"]

    def get_queryset(self):
        return GoodsReceipt.objects.select_related(
            "purchase_order__supplier", "location__warehouse", "received_by", "inspected_by").prefetch_related(
            Prefetch("lines", queryset=ReceiptLine.objects.select_related("po_line__product", "lot")))

    @extend_schema(request=InspectSerializer, responses=GoodsReceiptSerializer)
    @action(detail=True, methods=["post"], permission_classes=[WarehouseStaff])
    def inspect(self, request, pk=None):
        """Step 2: confirm counted, rejected and accepted quantities; accepted units are added to stock."""
        body = InspectSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            receipt = services.inspect(self.get_object(), request.user, body.validated_data["lines"],
                                       body.validated_data["notes"])
        except DjangoValidationError as exc:
            return _error(exc)
        receipt = self.get_queryset().get(pk=receipt.pk)
        audit.log(request, audit.Action.APPROVE, receipt, services.receipt_summary(receipt))
        return Response(self.get_serializer(receipt).data)


class SupplierPerformanceView(APIView):
    """On-time rate, average delay, lead time, fill rate and rejection rate per supplier."""

    permission_classes = [Managers]

    @extend_schema(parameters=[OpenApiParameter("supplier", int)], responses=dict)
    def get(self, request):
        supplier = request.query_params.get("supplier")
        supplier = Supplier.objects.filter(pk=supplier).first() if supplier else None
        return Response(services.supplier_performance(supplier))
