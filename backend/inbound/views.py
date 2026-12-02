from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import HasRole, RoleMatrix
from masterdata.models import Supplier
from system import audit

from . import services
from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine
from .serializers import (
    ArrivalSerializer, CloseSerializer, GoodsReceiptSerializer, InspectSerializer, PurchaseOrderSerializer,
)

Role = User.Role
# Purchase orders: Procurement Officer creates, approves, cancels and closes them; Warehouse Staff
# see approved ones and record arrival and inspection; the Logistics Manager can follow them.
POAccess = RoleMatrix.of(read=(Role.MANAGER, Role.STOREKEEPER, Role.PROCUREMENT), write=(Role.PROCUREMENT,))
CanSeeInbound = HasRole.of(Role.MANAGER, Role.STOREKEEPER, Role.PROCUREMENT)
WarehouseStaff = HasRole.of(Role.STOREKEEPER)
PerformanceReaders = HasRole.of(Role.MANAGER, Role.PROCUREMENT)


def _error(exc):
    return Response({"detail": " ".join(exc.messages)}, status=400)


class PurchaseOrderViewSet(viewsets.ModelViewSet):
    """Purchase orders. Procurement creates, approves, cancels and closes short; Warehouse Staff record arrivals."""

    serializer_class = PurchaseOrderSerializer
    permission_classes = [POAccess]
    filterset_fields = ["status", "supplier"]
    search_fields = ["number", "supplier__code", "supplier__name", "lines__product__sku"]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        qs = PurchaseOrder.objects.select_related(
            "supplier", "warehouse", "created_by", "approved_by", "closed_by").prefetch_related(
            Prefetch("lines", queryset=POLine.objects.select_related("product")), "receipts")
        # Warehouse Staff only need orders that are (or were) on their way.
        if not self.request.user.has_role(Role.MANAGER, Role.PROCUREMENT):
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
        """Procurement accepts that the outstanding (missing or rejected) quantity will not arrive."""
        body = CloseSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return self._run(request, services.close_short, audit.Action.UPDATE, reason=body.validated_data["reason"])

    @action(detail=True, methods=["post"], url_path="accept-proposed-date")
    def accept_proposed_date(self, request, pk=None):
        """Procurement accepts the supplier's proposed delivery date (it becomes the expected date)."""
        return self._decide_date(request, True)

    @action(detail=True, methods=["post"], url_path="decline-proposed-date")
    def decline_proposed_date(self, request, pk=None):
        """Procurement keeps the original expected date."""
        return self._decide_date(request, False)

    def _decide_date(self, request, accept):
        from .supplier_portal import decide_proposed_date

        try:
            po, proposed = decide_proposed_date(self.get_object(), request.user, accept)
        except DjangoValidationError as exc:
            return _error(exc)
        audit.log(request, audit.Action.APPROVE if accept else audit.Action.REJECT, po,
                  {"proposed_delivery_date": str(proposed), "expected_date": str(po.expected_date)})
        return Response(self.get_serializer(self.get_queryset().get(pk=po.pk)).data)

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

    permission_classes = [PerformanceReaders]

    @extend_schema(parameters=[OpenApiParameter("supplier", int)], responses=dict)
    def get(self, request):
        supplier = request.query_params.get("supplier")
        supplier = Supplier.objects.filter(pk=supplier).first() if supplier else None
        from .supplier_portal import response_stats

        rows = services.supplier_performance(supplier)
        responses = response_stats(supplier)
        known = {r["supplier"] for r in rows}
        for r in rows:
            r.update({k: v for k, v in responses.get(r["supplier"], {}).items() if k != "supplier"})
        # Suppliers with orders sent but no inspected delivery yet still show their response record
        for sid, resp in responses.items():
            if sid not in known:
                s = Supplier.objects.get(pk=sid)
                rows.append({"supplier": sid, "supplier_code": s.code, "supplier_name": s.name, "deliveries": 0, **resp})
        return Response(sorted(rows, key=lambda r: r["supplier_code"]))


class LeadTimeHistoryView(APIView):
    """Actual supplier lead times, one row per delivered product, in Model 2's training format.

    GET ?format=csv downloads a CSV to append to the Kaggle training data before retraining.
    """

    permission_classes = [PerformanceReaders]

    def get(self, request):
        import csv
        from django.http import HttpResponse

        from .supplier_portal import lead_time_history

        rows = lead_time_history()
        if request.query_params.get("download") == "csv":
            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="supplier_lead_time_history.csv"'
            if rows:
                writer = csv.DictWriter(response, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            return response
        return Response({"count": len(rows), "rows": rows[:200]})
