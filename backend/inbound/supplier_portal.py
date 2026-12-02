"""Supplier side of inbound: purchase orders sent to suppliers, their responses, delivery notices,
response statistics, and the lead-time history used to retrain Model 2.

Flow:
1. Procurement approves a PO        -> sent to the supplier (portal + email), status PENDING.
2. Supplier accepts or rejects       -> may confirm quantities and propose another delivery date;
                                        Procurement is emailed and decides on a proposed date.
3. Supplier sends delivery notices   -> dispatch date, expected arrival, quantities, tracking, status.
4. Warehouse records the arrival     -> can link the notice; announced quantities are kept for comparison.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import GoodsReceipt, POLine, PurchaseOrder, ReceiptLine, ShipmentNotice, ShipmentNoticeLine

S = PurchaseOrder.Status
SS = PurchaseOrder.SupplierStatus
N = ShipmentNotice.Status


# ------------------------------------------------------------------ email

def _send(subject, lines, recipients):
    recipients = sorted({r for r in recipients if r})
    if recipients:
        send_mail(subject, "\n".join(lines), settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=True)


def supplier_recipients(supplier):
    return [supplier.email, *supplier.portal_users.filter(is_active=True).values_list("email", flat=True)]


def _po_lines_text(po):
    return [f"  - {l.product.sku} {l.product.name}: {l.quantity_ordered} x {l.unit_price}" for l in po.lines.select_related("product")]


# ------------------------------------------------------------------ purchase orders to suppliers

def send_to_supplier(po):
    """Called when Procurement approves a PO: make it visible in the portal and email the supplier."""
    po.supplier_status, po.sent_to_supplier_at = SS.PENDING, timezone.now()
    po.save(update_fields=["supplier_status", "sent_to_supplier_at"])
    _send(
        f"New purchase order {po.number}",
        [f"Dear {po.supplier.name},", "", f"Please find our purchase order {po.number}:", *_po_lines_text(po), "",
         f"Requested delivery date: {po.expected_date or 'as soon as possible'}",
         f"Deliver to: {po.warehouse.name}, {po.warehouse.address}".rstrip(", "), "",
         f"Please accept or reject it in the supplier portal: {settings.FRONTEND_URL}/portal/orders/{po.pk}"],
        supplier_recipients(po.supplier),
    )


def check_supplier_user(user, po):
    """Supplier accounts may only act on their own company's orders (Admin may act on any)."""
    if user.role == user.Role.SUPPLIER and user.supplier_id != po.supplier_id:
        raise ValidationError("This purchase order belongs to another supplier.")


@transaction.atomic
def respond(po, user, accept, lines=None, proposed_date=None, note=""):
    """Supplier accepts (confirming quantities, optionally proposing a delivery date) or rejects with a reason."""
    po = PurchaseOrder.objects.select_for_update().select_related("supplier", "created_by").get(pk=po.pk)
    check_supplier_user(user, po)
    if po.status not in (S.APPROVED, S.PARTIAL) or po.supplier_status != SS.PENDING:
        raise ValidationError("This purchase order is not waiting for your response.")
    if not accept and not note.strip():
        raise ValidationError("Give a reason for rejecting the purchase order.")
    if proposed_date and proposed_date < timezone.localdate():
        raise ValidationError("The proposed delivery date cannot be in the past.")

    changes = []
    if accept:
        confirmed = {int(k): v for k, v in (lines or {}).items()}
        for line in po.lines.select_related("product"):
            qty = confirmed.get(line.pk, line.quantity_ordered)
            if qty is None or qty < 0 or qty > line.quantity_ordered:
                raise ValidationError(f"{line.product.sku}: confirm between 0 and {line.quantity_ordered} units.")
            line.quantity_confirmed = qty
            line.save(update_fields=["quantity_confirmed"])
            if qty < line.quantity_ordered:
                changes.append(f"{line.product.sku}: only {qty} of {line.quantity_ordered} confirmed")
        if proposed_date and proposed_date != po.expected_date:
            po.proposed_delivery_date = proposed_date
            changes.append(f"proposes delivery on {proposed_date} instead of {po.expected_date}")
    po.supplier_status = SS.ACCEPTED if accept else SS.REJECTED
    po.supplier_responded_at, po.supplier_responded_by, po.supplier_note = timezone.now(), user, note
    po.save()

    verdict = "accepted" if accept else "REJECTED"
    _send(
        f"{po.number} {verdict} by {po.supplier.name}",
        [f"{po.supplier.name} {verdict} purchase order {po.number}.", *(f"  - {c}" for c in changes),
         *([f"Reason: {note}"] if not accept else [f"Comment: {note}"] if note else []), "",
         f"Open it: {settings.FRONTEND_URL}/purchase-orders/{po.pk}"],
        [po.created_by.email],
    )
    return po


@transaction.atomic
def decide_proposed_date(po, user, accept):
    """Procurement accepts the supplier's proposed date (it becomes the expected date) or declines it."""
    po = PurchaseOrder.objects.select_for_update().select_related("supplier").get(pk=po.pk)
    if not po.proposed_delivery_date:
        raise ValidationError("The supplier has not proposed a different delivery date.")
    proposed = po.proposed_delivery_date
    if accept:
        po.expected_date = proposed
    po.proposed_delivery_date = None
    po.save(update_fields=["expected_date", "proposed_delivery_date"])
    _send(
        f"{po.number}: proposed delivery date {'accepted' if accept else 'declined'}",
        [f"Your proposed delivery date {proposed} for {po.number} was {'accepted' if accept else 'declined'}.",
         f"Expected delivery date: {po.expected_date}."],
        supplier_recipients(po.supplier),
    )
    return po, proposed


# ------------------------------------------------------------------ delivery notices

def notifiable_quantity(po_line, exclude_notice=None):
    """Outstanding quantity not yet announced in an open delivery notice."""
    open_notices = ShipmentNoticeLine.objects.filter(po_line=po_line).exclude(notice__status=N.RECEIVED)
    if exclude_notice is not None:
        open_notices = open_notices.exclude(notice=exclude_notice)
    announced = open_notices.aggregate(q=Sum("quantity"))["q"] or 0
    return max(po_line.quantity_outstanding - announced, 0)


@transaction.atomic
def create_notice(po, user, dispatch_date, expected_arrival_date, lines, tracking_reference="", carrier="", notes=""):
    """Supplier announces a delivery. `lines` = {po_line_id: quantity}."""
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    check_supplier_user(user, po)
    if po.status not in (S.APPROVED, S.PARTIAL) or po.supplier_status != SS.ACCEPTED:
        raise ValidationError("Delivery notices can only be sent for accepted, open purchase orders.")
    if expected_arrival_date < dispatch_date:
        raise ValidationError("The expected arrival cannot be before the dispatch date.")
    wanted = {int(k): int(v) for k, v in lines.items() if v}
    if not wanted:
        raise ValidationError("Enter the quantity being delivered for at least one product.")
    po_lines = {l.pk: l for l in po.lines.select_related("product")}
    notice = ShipmentNotice.objects.create(
        purchase_order=po, dispatch_date=dispatch_date, expected_arrival_date=expected_arrival_date,
        tracking_reference=tracking_reference, carrier=carrier, notes=notes, created_by=user)
    for line_id, qty in wanted.items():
        line = po_lines.get(line_id)
        if line is None:
            raise ValidationError("A line does not belong to this purchase order.")
        allowed = notifiable_quantity(line, exclude_notice=notice)
        if qty > allowed:
            raise ValidationError(f"{line.product.sku}: only {allowed} units are still to be delivered.")
        ShipmentNoticeLine.objects.create(notice=notice, po_line=line, quantity=qty)
    return notice


@transaction.atomic
def update_notice(notice, user, **fields):
    """Supplier updates dates, tracking or status (forward only: preparing > dispatched > in transit > delivered)."""
    notice = ShipmentNotice.objects.select_for_update().select_related("purchase_order").get(pk=notice.pk)
    check_supplier_user(user, notice.purchase_order)
    if notice.status == N.RECEIVED:
        raise ValidationError("The warehouse has already received this delivery.")
    status = fields.pop("status", None)
    if status:
        flow = ShipmentNotice.SUPPLIER_FLOW
        if status not in flow:
            raise ValidationError("Choose preparing, dispatched, in transit or delivered.")
        if flow.index(status) < flow.index(notice.status):
            raise ValidationError("A delivery status cannot go backwards.")
        notice.status = status
    for key in ("dispatch_date", "expected_arrival_date", "tracking_reference", "carrier", "notes"):
        if key in fields:
            setattr(notice, key, fields[key])
    if notice.expected_arrival_date < notice.dispatch_date:
        raise ValidationError("The expected arrival cannot be before the dispatch date.")
    notice.save()
    return notice


def link_notice_to_receipt(receipt, notice):
    """Warehouse recorded an arrival for this notice: keep the announced quantities and close the notice."""
    if notice.purchase_order_id != receipt.purchase_order_id:
        raise ValidationError("That delivery notice belongs to another purchase order.")
    if notice.status == N.RECEIVED:
        raise ValidationError("That delivery notice has already been received.")
    announced = {nl.po_line_id: nl.quantity for nl in notice.lines.all()}
    for rl in receipt.lines.all():
        rl.quantity_notified = announced.get(rl.po_line_id, 0)
        rl.save(update_fields=["quantity_notified"])
    receipt.shipment_notice = notice
    receipt.save(update_fields=["shipment_notice"])
    notice.status = N.RECEIVED
    notice.save(update_fields=["status", "updated_at"])


# ------------------------------------------------------------------ performance and AI data

def response_stats(supplier=None):
    """How each supplier responds to purchase orders."""
    pos = PurchaseOrder.objects.exclude(supplier_status__in=[SS.NOT_SENT])
    if supplier is not None:
        pos = pos.filter(supplier=supplier)
    out = {}
    for po in pos.select_related("supplier"):
        s = out.setdefault(po.supplier_id, {"supplier": po.supplier_id, "orders_sent": 0, "accepted": 0, "rejected": 0,
                                             "pending": 0, "date_changes": 0, "response_hours": []})
        s["orders_sent"] += 1
        s[{SS.ACCEPTED: "accepted", SS.REJECTED: "rejected"}.get(po.supplier_status, "pending")] += 1
        if po.supplier_responded_at and po.sent_to_supplier_at:
            s["response_hours"].append((po.supplier_responded_at - po.sent_to_supplier_at).total_seconds() / 3600)
        if po.proposed_delivery_date:
            s["date_changes"] += 1
    for s in out.values():
        answered = s["accepted"] + s["rejected"]
        hours = s.pop("response_hours")
        s["acceptance_rate"] = round(s["accepted"] / answered, 3) if answered else None
        s["avg_response_hours"] = round(sum(hours) / len(hours), 1) if hours else None
        s["with_delivery_notice"] = GoodsReceipt.objects.filter(
            purchase_order__supplier_id=s["supplier"], shipment_notice__isnull=False).count()
    return out


def lead_time_history():
    """One row per accepted delivery line, with the columns Model 2 is trained on plus the actual lead time.

    Columns match the Kaggle training data, so the file can be appended to it to retrain the model.
    """
    from ai_engine.models import DemandHistory
    from masterdata.models import SupplierProduct

    promised = {(sp.supplier_id, sp.product_id): sp.promised_lead_time_days for sp in SupplierProduct.objects.all()}
    rows = []
    lines = (ReceiptLine.objects.filter(receipt__status=GoodsReceipt.Status.ACCEPTED,
                                        receipt__purchase_order__order_date__isnull=False)
             .select_related("receipt__purchase_order__supplier", "po_line__product")
             .order_by("receipt__arrival_date", "id"))
    for rl in lines:
        po, product = rl.receipt.purchase_order, rl.po_line.product
        promo = DemandHistory.objects.filter(product=product, date=po.order_date, promotion_flag=True).exists()
        rows.append({
            "supplier_id": po.supplier.code,
            "expected_supplier_lead_time_days": promised.get((po.supplier_id, product.pk), ""),
            "product_id": product.sku,
            "product_category": product.category,
            "promotion_flag": int(promo),
            "order_month": po.order_date.month,
            "order_day_of_week": po.order_date.weekday(),
            "actual_supplier_lead_time_days": rl.receipt.lead_time_days,
            "order_date": po.order_date.isoformat(),
            "arrival_date": rl.receipt.arrival_date.isoformat(),
            "expected_date": po.expected_date.isoformat() if po.expected_date else "",
            "delay_days": rl.receipt.delay_days if rl.receipt.delay_days is not None else "",
            "quantity_ordered": rl.po_line.quantity_ordered,
            "quantity_received": rl.quantity_received if rl.quantity_received is not None else "",
            "quantity_rejected": rl.quantity_rejected,
            "po_number": po.number,
            "receipt_number": rl.receipt.number,
        })
    return rows
