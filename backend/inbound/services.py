"""Inbound workflow.

1. Manager creates a PO (supplier, products, quantities; expected delivery date optional).
2. Manager approves it: order date = today; expected date = the Manager's date, or today + promised lead time.
3. Warehouse staff record the ARRIVAL (actual date, delivery note). Stock does not change yet.
4. Staff INSPECT: per line, count what arrived, reject damaged or wrong goods, give lot and expiry.
5. The system compares ordered / expected / received / rejected and records delay and lead time.
6. Only ACCEPTED units are added to stock. Missing and rejected units stay outstanding on the PO
   until they arrive or the Manager closes the PO short.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from inventory.models import Lot, StockMovement
from inventory.services import record_movement
from masterdata.models import Location

from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine

S = PurchaseOrder.Status
R = GoodsReceipt.Status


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
    if po.expected_date is None or po.expected_date < po.order_date:
        po.expected_date = po.expected_from_lead_times()
    po.save()
    from .supplier_portal import send_to_supplier

    send_to_supplier(po)  # visible in the supplier portal, and emailed
    return po


@transaction.atomic
def cancel(po, user):
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status in (S.RECEIVED, S.CLOSED, S.CANCELLED):
        raise ValidationError(f"A {po.get_status_display().lower()} purchase order cannot be cancelled.")
    if po.receipts.exists():
        raise ValidationError("Goods have already arrived on this PO; close it short instead.")
    po.status = S.CANCELLED
    po.save(update_fields=["status"])
    return po


@transaction.atomic
def close_short(po, user, reason=""):
    """Manager accepts that the outstanding quantity will not arrive."""
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status not in (S.APPROVED, S.PARTIAL):
        raise ValidationError("Only open purchase orders can be closed short.")
    if po.receipts.filter(status=R.ARRIVED).exists():
        raise ValidationError("A delivery is still waiting for inspection; finish it first.")
    po.status, po.closed_by, po.closed_at, po.close_reason = S.CLOSED, user, timezone.now(), reason
    po.save()
    return po


@transaction.atomic
def record_arrival(po, user, arrival_date=None, delivery_note="", shipment_notice=None):
    """Step 1 of receiving: the delivery is at the dock. Creates the receipt with expected quantities."""
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status not in (S.APPROVED, S.PARTIAL):
        raise ValidationError("Deliveries can only be recorded against an approved, open purchase order.")
    if po.receipts.filter(status=R.ARRIVED).exists():
        raise ValidationError("A delivery for this PO is already waiting for inspection.")
    arrival_date = arrival_date or timezone.localdate()
    if arrival_date > timezone.localdate():
        raise ValidationError("The arrival date cannot be in the future.")
    if po.order_date and arrival_date < po.order_date:
        raise ValidationError("The arrival date cannot be before the order date.")

    open_lines = [line for line in po.lines.select_related("product") if line.quantity_outstanding > 0]
    receipt = GoodsReceipt.objects.create(
        purchase_order=po, location=receiving_location(po.warehouse), received_by=user,
        arrival_date=arrival_date, expected_date=po.expected_date, delivery_note=delivery_note)
    ReceiptLine.objects.bulk_create(
        ReceiptLine(receipt=receipt, po_line=line, quantity_expected=line.quantity_outstanding)
        for line in open_lines)
    if shipment_notice is not None:
        from .supplier_portal import link_notice_to_receipt

        link_notice_to_receipt(receipt, shipment_notice)
        if not delivery_note and shipment_notice.tracking_reference:
            receipt.delivery_note = shipment_notice.tracking_reference
            receipt.save(update_fields=["delivery_note"])
    return receipt


@transaction.atomic
def inspect(receipt, user, lines, notes=""):
    """Step 2: confirm counted and rejected quantities. Accepted units go into stock as new lots.

    `lines` = [{"line": receipt line id, "quantity_received", "quantity_rejected", "reject_reason",
                "lot_number", "expiry_date", "manufactured_date"}]
    """
    receipt = GoodsReceipt.objects.select_for_update().select_related("purchase_order__supplier").get(pk=receipt.pk)
    if receipt.status != R.ARRIVED:
        raise ValidationError("This delivery has already been inspected.")
    po = receipt.purchase_order
    by_id = {item["line"]: item for item in lines}
    receipt_lines = list(receipt.lines.select_related("po_line__product"))
    missing = [rl.po_line.product.sku for rl in receipt_lines if rl.pk not in by_id]
    if missing:
        raise ValidationError(f"Enter the counted quantity for every line ({', '.join(missing)}); use 0 if none arrived.")

    for rl in receipt_lines:
        item = by_id[rl.pk]
        sku = rl.po_line.product.sku
        received, rejected = int(item["quantity_received"]), int(item.get("quantity_rejected") or 0)
        if received < 0 or rejected < 0:
            raise ValidationError(f"{sku}: quantities cannot be negative.")
        if rejected > received:
            raise ValidationError(f"{sku}: cannot reject more than was received ({received}).")
        if rejected and not item.get("reject_reason"):
            raise ValidationError(f"{sku}: give a reason for the {rejected} rejected units.")
        accepted = received - rejected
        if accepted > rl.quantity_expected:
            raise ValidationError(f"{sku}: only {rl.quantity_expected} expected. Reject the extra "
                                  f"{accepted - rl.quantity_expected} units (over-delivery) or return them.")
        rl.quantity_received, rl.quantity_rejected = received, rejected
        rl.reject_reason = (item.get("reject_reason") or "") if rejected else ""
        rl.quantity_accepted = accepted
        if accepted:
            lot = Lot.objects.create(
                product=rl.po_line.product, supplier=po.supplier,
                lot_number=item.get("lot_number") or f"TMP-{receipt.pk}-{rl.pk}",
                expiry_date=item.get("expiry_date") or None, manufactured_date=item.get("manufactured_date") or None)
            if not item.get("lot_number"):
                lot.lot_number = f"L-{lot.pk:06d}"
                lot.save(update_fields=["lot_number"])
            rl.lot = lot
            rl.movement = record_movement(
                user=user, movement_type=StockMovement.Type.RECEIVE, product=rl.po_line.product, lot=lot,
                quantity=accepted, to_location=receipt.location, reference=f"{po.number} / {receipt.number}")
        rl.save()

    receipt.status, receipt.inspected_by, receipt.inspected_at = R.ACCEPTED, user, timezone.now()
    receipt.inspection_notes = notes
    receipt.save()
    po.update_status()
    return receipt


def receipt_summary(receipt):
    """Ordered vs received comparison for one delivery (the records in step 6)."""
    lines = list(receipt.lines.select_related("po_line"))
    inspected = receipt.status == R.ACCEPTED
    promised = receipt.purchase_order.promised_lead_time_days
    return {
        "expected": sum(l.quantity_expected for l in lines),
        "received": sum(l.quantity_received or 0 for l in lines) if inspected else None,
        "missing": sum(l.quantity_missing or 0 for l in lines) if inspected else None,
        "rejected": sum(l.quantity_rejected for l in lines) if inspected else None,
        "accepted": sum(l.quantity_accepted for l in lines) if inspected else None,
        "delay_days": receipt.delay_days,
        "lead_time_days": receipt.lead_time_days,
        "promised_lead_time_days": promised,
        "lead_time_vs_promised": (receipt.lead_time_days - promised)
        if receipt.lead_time_days is not None and promised is not None else None,
    }


def supplier_performance(supplier=None):
    """Delivery record per supplier from inspected receipts."""
    receipts = GoodsReceipt.objects.filter(status=R.ACCEPTED, expected_date__isnull=False)
    if supplier is not None:
        receipts = receipts.filter(purchase_order__supplier=supplier)
    out = []
    by_supplier = receipts.values("purchase_order__supplier", "purchase_order__supplier__code",
                                  "purchase_order__supplier__name").annotate(n=Count("id"))
    for row in by_supplier:
        rs = list(receipts.filter(purchase_order__supplier=row["purchase_order__supplier"])
                  .select_related("purchase_order"))
        delays = [r.delay_days for r in rs]
        lead = [r.lead_time_days for r in rs if r.lead_time_days is not None]
        q = ReceiptLine.objects.filter(receipt__in=rs).aggregate(
            expected=Coalesce(Sum("quantity_expected"), 0), received=Coalesce(Sum("quantity_received"), 0),
            rejected=Coalesce(Sum("quantity_rejected"), 0), accepted=Coalesce(Sum("quantity_accepted"), 0))
        out.append({
            "supplier": row["purchase_order__supplier"], "supplier_code": row["purchase_order__supplier__code"],
            "supplier_name": row["purchase_order__supplier__name"], "deliveries": len(rs),
            "on_time_rate": round(sum(1 for d in delays if d <= 0) / len(delays), 3),
            "avg_delay_days": round(sum(max(d, 0) for d in delays) / len(delays), 1),
            "avg_lead_time_days": round(sum(lead) / len(lead), 1) if lead else None,
            "fill_rate": round(q["received"] / q["expected"], 3) if q["expected"] else None,
            "rejection_rate": round(q["rejected"] / q["received"], 3) if q["received"] else None,
            **q,
        })
    return sorted(out, key=lambda r: r["supplier_code"])


def on_order_by_product(product_ids=None):
    """Units ordered from suppliers but not yet accepted into stock (approved or partly received POs)."""
    qs = POLine.objects.filter(purchase_order__status__in=[S.APPROVED, S.PARTIAL])
    if product_ids is not None:
        qs = qs.filter(product_id__in=product_ids)
    qs = qs.annotate(accepted=Coalesce(Sum("receipt_lines__quantity_accepted",
                                           filter=Q(receipt_lines__receipt__status=R.ACCEPTED)), 0)).annotate(
        outstanding=F("quantity_ordered") - F("accepted"))
    out = {}
    for line in qs:
        out[line.product_id] = out.get(line.product_id, 0) + max(line.outstanding, 0)
    return out
