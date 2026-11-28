"""Inbound workflow: approve a purchase order, then receive goods against it."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from inventory.models import Lot, StockMovement
from inventory.services import record_movement
from masterdata.models import Location

from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine

S = PurchaseOrder.Status


def receiving_location(warehouse):
    loc = warehouse.locations.filter(kind=Location.Kind.RECEIVING, is_active=True).first()
    if loc is None:
        raise ValidationError(f"Warehouse {warehouse.code} has no receiving dock location.")
    return loc


@transaction.atomic
def approve(po, user):
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status != S.DRAFT:
        raise ValidationError("Only draft purchase orders can be approved.")
    if not po.lines.exists():
        raise ValidationError("Add at least one line before approving.")
    po.status, po.approved_by, po.approved_at = S.APPROVED, user, timezone.now()
    po.order_date = timezone.localdate()
    po.expected_date = po.expected_from_lead_times()
    po.save()
    return po


@transaction.atomic
def cancel(po, user):
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status in (S.RECEIVED, S.CANCELLED):
        raise ValidationError(f"A {po.get_status_display().lower()} purchase order cannot be cancelled.")
    if po.receipts.exists():
        raise ValidationError("Goods have already been received on this PO; it cannot be cancelled.")
    po.status = S.CANCELLED
    po.save(update_fields=["status"])
    return po


@transaction.atomic
def receive(po, user, lines, delivery_note=""):
    """Receive goods. `lines` = [{po_line, quantity, lot_number?, expiry_date?, manufactured_date?}].

    Each line creates a lot (its QR label) and a RECEIVE movement into the receiving dock.
    Partial receipts are allowed; receiving more than is outstanding is not.
    """
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status not in (S.APPROVED, S.PARTIAL):
        raise ValidationError("Goods can only be received against an approved purchase order.")
    lines = [line for line in lines if line.get("quantity")]
    if not lines:
        raise ValidationError("Enter a received quantity for at least one line.")

    dock = receiving_location(po.warehouse)
    receipt = GoodsReceipt.objects.create(purchase_order=po, location=dock, received_by=user,
                                          delivery_note=delivery_note)
    for item in lines:
        po_line = POLine.objects.select_related("product").get(pk=item["po_line"], purchase_order=po)
        qty = int(item["quantity"])
        if qty > po_line.quantity_outstanding:
            raise ValidationError(f"{po_line.product.sku}: only {po_line.quantity_outstanding} outstanding, "
                                  f"{qty} entered.")
        lot = Lot.objects.create(
            product=po_line.product, supplier=po.supplier,
            lot_number=item.get("lot_number") or f"TMP-{receipt.pk}-{po_line.pk}",
            expiry_date=item.get("expiry_date") or None, manufactured_date=item.get("manufactured_date") or None,
        )
        if not item.get("lot_number"):
            lot.lot_number = f"L-{lot.pk:06d}"
            lot.save(update_fields=["lot_number"])
        movement = record_movement(user=user, movement_type=StockMovement.Type.RECEIVE, product=po_line.product,
                                   lot=lot, quantity=qty, to_location=dock,
                                   reference=f"{po.number} / {receipt.number}")
        ReceiptLine.objects.create(receipt=receipt, po_line=po_line, quantity=qty, lot=lot, movement=movement)
    po.update_status()
    return receipt


def on_order_by_product(product_ids=None):
    """Units ordered from suppliers but not yet received (approved or partly received POs)."""
    from django.db.models import F, Sum
    from django.db.models.functions import Coalesce

    qs = POLine.objects.filter(purchase_order__status__in=[S.APPROVED, S.PARTIAL])
    if product_ids is not None:
        qs = qs.filter(product_id__in=product_ids)
    qs = qs.annotate(received=Coalesce(Sum("receipt_lines__quantity"), 0)).annotate(
        outstanding=F("quantity_ordered") - F("received"))
    out = {}
    for line in qs:
        out[line.product_id] = out.get(line.product_id, 0) + max(line.outstanding, 0)
    return out
