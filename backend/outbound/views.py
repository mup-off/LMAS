from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import HasRole, RoleMatrix
from system import audit

from . import services
from .models import PickLine, PickList, SalesOrder, Shipment, SOLine
from .serializers import (
    DeliverySerializer, PackSerializer, PickListSerializer, PickRequestSerializer, PrioritySerializer, SalesOrderSerializer,
    ShipmentSerializer,
)

Role = User.Role


def _error(exc):
    return Response({"detail": " ".join(exc.messages)}, status=400)


class SalesOrderViewSet(viewsets.ModelViewSet):
    """Managers create sales orders, set priority and allocate stock (FEFO) into a pick list."""

    serializer_class = SalesOrderSerializer
    # Customer orders: the Logistics Manager creates and allocates them; Warehouse Staff and
    # Dispatch Staff can view them (Warehouse Staff also record packing).
    permission_classes = [RoleMatrix.of(read=(Role.MANAGER, Role.STOREKEEPER, Role.DISPATCHER), write=(Role.MANAGER,))]
    filterset_fields = ["status", "priority", "customer"]
    search_fields = ["number", "customer__code", "customer__name", "lines__product__sku"]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        return (SalesOrder.objects.select_related("customer", "warehouse", "created_by", "shipment")
                .prefetch_related(Prefetch("lines", queryset=SOLine.objects.select_related("product")), "pick_lists")
                .distinct())

    def perform_create(self, serializer):
        serializer.save()
        audit.log(self.request, audit.Action.CREATE, serializer.instance)

    def perform_update(self, serializer):
        serializer.save()
        audit.log(self.request, audit.Action.UPDATE, serializer.instance)

    @action(detail=True, methods=["post"])
    def allocate(self, request, pk=None):
        """Reserve stock (FEFO, then FIFO) and create the pick list."""
        try:
            pick_list = services.allocate(self.get_object(), request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.CREATE, pick_list)
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        try:
            so = services.cancel_order(self.get_object(), request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.UPDATE, so, {"status": {"to": "CANCELLED"}})
        return Response(self.get_serializer(so).data)

    @extend_schema(request=PackSerializer, responses=SalesOrderSerializer)
    @action(detail=True, methods=["post"], permission_classes=[HasRole.of(Role.STOREKEEPER)])
    def pack(self, request, pk=None):
        """Warehouse Staff record packing of a fully picked order (number of packages, weight)."""
        body = PackSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            so = services.pack(self.get_object(), request.user, **body.validated_data)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.UPDATE, so, {"status": {"to": "PACKED"}, "packages": so.packages})
        return Response(self.get_serializer(so).data)

    @extend_schema(request=PrioritySerializer, responses=SalesOrderSerializer)
    @action(detail=True, methods=["post"], url_path="set-priority")
    def set_priority(self, request, pk=None):
        body = PrioritySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        so = self.get_object()
        if so.status in (SalesOrder.Status.DELIVERED, SalesOrder.Status.CANCELLED):
            return Response({"detail": "This order is closed."}, status=400)
        old, so.priority = so.priority, body.validated_data["priority"]
        so.save(update_fields=["priority"])
        audit.log(request, audit.Action.UPDATE, so, {"priority": {"from": old, "to": so.priority}})
        return Response(self.get_serializer(so).data)


class PickListViewSet(viewsets.ReadOnlyModelViewSet):
    """Pick lists. Storekeepers confirm each line by scanning the lot's QR code."""

    serializer_class = PickListSerializer
    permission_classes = [HasRole.of(Role.MANAGER, Role.STOREKEEPER)]
    filterset_fields = ["status", "sales_order"]

    def get_queryset(self):
        return PickList.objects.select_related("sales_order__customer").prefetch_related(
            Prefetch("lines", queryset=PickLine.objects.select_related("product", "lot", "from_location", "picked_by")))

    @extend_schema(request=PickRequestSerializer, responses=PickListSerializer)
    @action(detail=True, methods=["post"], permission_classes=[HasRole.of(Role.STOREKEEPER)])
    def pick(self, request, pk=None):
        body = PickRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        pick_list = self.get_object()
        line = pick_list.lines.filter(pk=body.validated_data["line"]).first()
        if line is None:
            return Response({"detail": "That line is not on this pick list."}, status=400)
        try:
            services.confirm_pick(line, request.user, body.validated_data["scanned_code"],
                                  body.validated_data["scanned_location"])
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(self.get_serializer(self.get_queryset().get(pk=pick_list.pk)).data)


class ShipmentViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                      mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Dispatchers create shipments for picked orders, dispatch them and confirm delivery."""

    serializer_class = ShipmentSerializer
    permission_classes = [RoleMatrix.of(read=(Role.MANAGER, Role.DISPATCHER), write=(Role.DISPATCHER,))]
    filterset_fields = ["status", "sales_order__priority"]
    search_fields = ["number", "sales_order__number", "sales_order__customer__name", "tracking_number"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = Shipment.objects.select_related("sales_order__customer", "dispatched_by").prefetch_related(
            "sales_order__lines__product")
        if self.request.query_params.get("late") == "true":
            qs = qs.filter(pk__in=services.late_shipments().values("pk"))
        return qs

    def create(self, request, *args, **kwargs):
        so = SalesOrder.objects.filter(pk=request.data.get("sales_order")).first()
        if so is None:
            return Response({"sales_order": "Choose a picked sales order."}, status=400)
        try:
            shipment = services.create_shipment(so, request.user, request.data.get("carrier", ""),
                                                request.data.get("tracking_number", ""), request.data.get("vehicle", ""))
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.CREATE, shipment)
        return Response(self.get_serializer(shipment).data, status=201)

    @action(detail=True, methods=["post"], url_path="dispatch")
    def dispatch_shipment(self, request, pk=None):
        # Named dispatch_shipment: a method called "dispatch" would replace the view's request dispatcher.
        try:
            shipment = services.dispatch(self.get_object(), request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.UPDATE, shipment, {"status": {"to": "DISPATCHED"}})
        return Response(self.get_serializer(shipment).data)

    @extend_schema(request=DeliverySerializer, responses=ShipmentSerializer)
    @action(detail=True, methods=["post"], url_path="confirm-delivery")
    def confirm_delivery(self, request, pk=None):
        body = DeliverySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            shipment = services.confirm_delivery(self.get_object(), request.user, **body.validated_data)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.UPDATE, shipment,
                  {"status": {"to": "DELIVERED"}, "delivered_date": str(shipment.delivered_date)})
        return Response(self.get_serializer(shipment).data)
