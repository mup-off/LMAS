from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import HasRole, RoleMatrix
from masterdata.models import Location, Product

from django.core.exceptions import ValidationError as DjangoValidationError

from accounts.permissions import IsManager
from system import audit

from .models import AdjustmentRequest, Lot, StockMovement
from .serializers import (
    AdjustmentRequestSerializer, ConditionSerializer, LotSerializer, ReviewSerializer, StockBalanceSerializer, StockMovementSerializer,
)
from .services import review_adjustment, stock_balances

Role = User.Role


class LotViewSet(viewsets.ModelViewSet):
    queryset = Lot.objects.select_related("product", "supplier")
    serializer_class = LotSerializer
    # Lots and their trace: operations roles read; Warehouse Staff create lots and set their condition.
    permission_classes = [RoleMatrix.of(read=(Role.MANAGER, Role.STOREKEEPER, Role.DISPATCHER),
                                        write=(Role.STOREKEEPER,))]
    filterset_fields = ["product", "supplier"]
    search_fields = ["lot_number", "product__sku"]
    lookup_value_regex = r"\d+"

    @extend_schema(responses=StockMovementSerializer(many=True))
    @action(detail=True)
    def trace(self, request, pk=None):
        """Full history of a lot, oldest first, plus where it is now."""
        lot = self.get_object()
        movements = lot.movements.select_related(
            "product", "from_location__warehouse", "to_location__warehouse", "user",
        ).order_by("created_at", "id")
        return Response({
            "lot": LotSerializer(lot).data,
            "origin": _lot_origin(lot),
            "destinations": _lot_destinations(lot),
            "current_stock": _balance_rows(stock_balances(lot=lot)),
            "movements": StockMovementSerializer(movements, many=True).data,
        })

    @extend_schema(request=ConditionSerializer, responses=LotSerializer)
    @action(detail=True, methods=["post"], url_path="set-condition")
    def set_condition(self, request, pk=None):
        """Warehouse Staff: mark a lot good, damaged, quarantined or expired (only good lots are allocated)."""
        from django.utils import timezone

        body = ConditionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        lot = self.get_object()
        old = lot.condition
        lot.condition, lot.condition_note = body.validated_data["condition"], body.validated_data["note"]
        lot.condition_updated_at, lot.condition_updated_by = timezone.now(), request.user
        lot.save()
        audit.log(request, audit.Action.UPDATE, lot,
                  {"condition": {"from": old, "to": lot.condition}, "note": lot.condition_note})
        return Response(LotSerializer(lot).data)

    @action(detail=False, url_path=r"by-number/(?P<lot_number>[^/]+)")
    def by_number(self, request, lot_number=None):
        """Look up a lot by the number in its QR code (accepts 'LOT:L-000001' or 'L-000001')."""
        number = lot_number.removeprefix("LOT:")
        lot = self.get_queryset().filter(lot_number=number).first()
        if lot is None:
            return Response({"detail": "Lot not found."}, status=404)
        return Response(LotSerializer(lot).data)


class StockMovementViewSet(mixins.CreateModelMixin, mixins.ListModelMixin,
                           mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """The stock ledger. Movements can be added and read, never changed or deleted."""

    queryset = StockMovement.objects.select_related(
        "product", "lot", "from_location__warehouse", "to_location__warehouse", "user",
    )
    serializer_class = StockMovementSerializer
    permission_classes = [RoleMatrix.of(read=(Role.MANAGER, Role.STOREKEEPER), write=(Role.STOREKEEPER, Role.DISPATCHER))]
    filterset_fields = ["movement_type", "product", "lot", "from_location", "to_location", "user"]
    search_fields = ["reference", "product__sku", "lot__lot_number"]
    ordering_fields = ["created_at"]


def _lot_origin(lot):
    """Where the lot came from: supplier, purchase order and goods receipt."""
    from inbound.models import ReceiptLine

    rl = (ReceiptLine.objects.select_related("receipt__purchase_order__supplier", "receipt__received_by")
          .filter(lot=lot).first())
    if rl is None:
        return {"supplier": lot.supplier.name if lot.supplier else None}
    po = rl.receipt.purchase_order
    return {
        "supplier": po.supplier.name, "supplier_code": po.supplier.code, "po_number": po.number,
        "order_date": po.order_date, "expected_date": rl.receipt.expected_date,
        "receipt_number": rl.receipt.number, "received_at": rl.receipt.arrival_date,
        "received_by": rl.receipt.received_by.username, "quantity": rl.quantity_accepted,
        "quantity_rejected": rl.quantity_rejected, "delay_days": rl.receipt.delay_days,
        "lead_time_days": rl.receipt.lead_time_days,
    }


def _lot_destinations(lot):
    """Which customers received the lot: sales orders, quantities and shipments."""
    from django.db.models import Sum

    from outbound.models import PickLine, PickList, SalesOrder

    rows = (PickLine.objects.filter(lot=lot).exclude(pick_list__status=PickList.Status.CANCELLED)
            .values("pick_list__sales_order").annotate(q=Sum("quantity")))
    orders = SalesOrder.objects.select_related("customer").in_bulk([r["pick_list__sales_order"] for r in rows])
    out = []
    for r in rows:
        so = orders[r["pick_list__sales_order"]]
        sh = getattr(so, "shipment", None)
        out.append({
            "so_number": so.number, "customer": so.customer.name, "quantity": r["q"], "order_status": so.status,
            "shipment_number": sh.number if sh else None, "shipment_status": sh.status if sh else None,
            "delivered_date": sh.delivered_date if sh else None,
        })
    return out


def _balance_rows(balances):
    """Turn {(product_id, lot_id, location_id): qty} into serializable rows."""
    product_ids = {p for p, _, _ in balances}
    lot_ids = {lot for _, lot, _ in balances if lot}
    location_ids = {loc for _, _, loc in balances if loc}
    products = Product.objects.in_bulk(product_ids)
    lots = Lot.objects.in_bulk(lot_ids)
    locations = Location.objects.select_related("warehouse").in_bulk(location_ids)
    rows = []
    for (p, lot_id, loc_id), qty in balances.items():
        lot, loc = lots.get(lot_id), locations.get(loc_id)
        rows.append({
            "product": p, "product_sku": products[p].sku, "product_name": products[p].name,
            "lot": lot_id, "lot_number": lot.lot_number if lot else None,
            "expiry_date": lot.expiry_date if lot else None, "lot_condition": lot.condition if lot else None,
            "location": loc_id, "location_code": loc.code if loc else None,
            "warehouse_code": loc.warehouse.code if loc else None,
            "quantity": qty,
        })
    rows.sort(key=lambda r: (r["product_sku"], r["warehouse_code"] or "", r["location_code"] or ""))
    return StockBalanceSerializer(rows, many=True).data


class StockView(APIView):
    """Stock on hand, calculated from the ledger."""

    permission_classes = [HasRole.of(Role.MANAGER, Role.STOREKEEPER)]

    @extend_schema(
        parameters=[
            OpenApiParameter("product", int), OpenApiParameter("location", int),
            OpenApiParameter("warehouse", int), OpenApiParameter("lot", int),
            OpenApiParameter("group_by", str, enum=["detail", "product"],
                             description="detail = per product, lot and location (default); "
                                         "product = one total per product"),
        ],
        responses=StockBalanceSerializer(many=True),
    )
    def get(self, request):
        params = request.query_params
        balances = stock_balances(
            product=params.get("product"), location=params.get("location"),
            warehouse=params.get("warehouse"), lot=params.get("lot"),
        )
        if params.get("group_by") == "product":
            totals = {}
            for (p, _, _), qty in balances.items():
                totals[p] = totals.get(p, 0) + qty
            products = Product.objects.in_bulk(totals.keys())
            data = sorted(
                ({"product": p, "product_sku": products[p].sku, "product_name": products[p].name,
                  "quantity": q} for p, q in totals.items()),
                key=lambda r: r["product_sku"],
            )
            return Response(data)
        return Response(_balance_rows(balances))


class AdjustmentRequestViewSet(mixins.CreateModelMixin, mixins.ListModelMixin,
                               mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Stock adjustment requests.

    Storekeepers create them and see their own; Managers see all and approve or reject the
    ones above the approval threshold (see system settings).
    """

    serializer_class = AdjustmentRequestSerializer
    filterset_fields = ["status", "product", "direction"]
    permission_classes = [RoleMatrix.of(read=(Role.MANAGER, Role.STOREKEEPER), write=(Role.STOREKEEPER,))]

    def get_queryset(self):
        qs = AdjustmentRequest.objects.select_related(
            "product", "lot", "location__warehouse", "requested_by", "reviewed_by")
        user = self.request.user
        if user.has_role(Role.MANAGER):
            return qs
        if user.has_role(Role.STOREKEEPER):
            return qs.filter(requested_by=user)
        return qs.none()

    def get_permissions(self):
        if self.action in ("approve", "reject"):
            return [IsManager()]
        return super().get_permissions()

    def _review(self, request, approve):
        body = ReviewSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        adj = self.get_object()
        try:
            adj = review_adjustment(adj, user=request.user, approve=approve, note=body.validated_data["note"])
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=400)
        audit.log(request, audit.Action.APPROVE if approve else audit.Action.REJECT, adj,
                  {"note": body.validated_data["note"]})
        return Response(self.get_serializer(adj).data)

    @extend_schema(request=ReviewSerializer, responses=AdjustmentRequestSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._review(request, True)

    @extend_schema(request=ReviewSerializer, responses=AdjustmentRequestSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._review(request, False)
