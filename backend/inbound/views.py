from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import HasRole
from system import audit

from . import services
from .models import GoodsReceipt, POLine, PurchaseOrder
from .serializers import GoodsReceiptSerializer, PurchaseOrderSerializer, ReceiveSerializer

Role = User.Role
CanSeeInbound = HasRole.of(Role.MANAGER, Role.STOREKEEPER)


class ManagerWritesInboundRead(HasRole):
    """Managers (and Admin) create and change POs; Storekeepers can read them."""

    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return CanSeeInbound().has_permission(request, view)
        return bool(request.user and request.user.is_authenticated and request.user.has_role(Role.MANAGER))


def _error(exc):
    return Response({"detail": " ".join(exc.messages)}, status=400)


class PurchaseOrderViewSet(viewsets.ModelViewSet):
    serializer_class = PurchaseOrderSerializer
    permission_classes = [ManagerWritesInboundRead]
    filterset_fields = ["status", "supplier"]
    search_fields = ["number", "supplier__code", "supplier__name", "lines__product__sku"]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        qs = PurchaseOrder.objects.select_related("supplier", "warehouse", "created_by", "approved_by").prefetch_related(
            Prefetch("lines", queryset=POLine.objects.select_related("product")))
        # Storekeepers only need orders that are (or were) on their way.
        if not self.request.user.has_role(Role.MANAGER):
            qs = qs.exclude(status__in=[PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.CANCELLED])
        return qs.distinct()

    def perform_create(self, serializer):
        serializer.save()
        audit.log(self.request, audit.Action.CREATE, serializer.instance)

    def perform_update(self, serializer):
        serializer.save()
        audit.log(self.request, audit.Action.UPDATE, serializer.instance)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        try:
            po = services.approve(self.get_object(), request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.APPROVE, po)
        return Response(self.get_serializer(po).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        try:
            po = services.cancel(self.get_object(), request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.UPDATE, po, {"status": {"to": "CANCELLED"}})
        return Response(self.get_serializer(po).data)

    @extend_schema(request=ReceiveSerializer, responses=GoodsReceiptSerializer)
    @action(detail=True, methods=["post"], permission_classes=[HasRole.of(Role.STOREKEEPER)])
    def receive(self, request, pk=None):
        """Storekeeper receives goods (partial receipts allowed). Creates lots and RECEIVE movements."""
        body = ReceiveSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            receipt = services.receive(self.get_object(), request.user, body.validated_data["lines"],
                                       body.validated_data["delivery_note"])
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.CREATE, receipt)
        return Response(GoodsReceiptSerializer(receipt).data, status=201)


class GoodsReceiptViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GoodsReceipt.objects.select_related(
        "purchase_order__supplier", "location__warehouse", "received_by").prefetch_related(
        "lines__po_line__product", "lines__lot")
    serializer_class = GoodsReceiptSerializer
    permission_classes = [CanSeeInbound]
    filterset_fields = ["purchase_order"]
