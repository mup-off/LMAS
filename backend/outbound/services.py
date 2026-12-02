"""Outbound workflow: allocate (FEFO/FIFO) → pick by scanning → ship → dispatch → confirm delivery."""
from collections import defaultdict
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from inventory.models import Lot, StockMovement
from inventory.services import record_movement, stock_balances
from masterdata.models import Location, Product

from .models import PickLine, PickList, SalesOrder, Shipment, SOLine

SO = SalesOrder.Status
T = StockMovement.Type


def staging_location(warehouse):
    loc = warehouse.locations.filter(kind=Location.Kind.STAGING, is_active=True).first()
    if loc is None:
        raise ValidationError(f"Warehouse {warehouse.code} has no dispatch staging location.")
    return loc


def reserved_in_bins(product_ids=None):
    """Stock already promised to open pick lists but not yet picked: {(product, lot, location): qty}."""
    qs = PickLine.objects.filter(pick_list__status=PickList.Status.OPEN, picked_at__isnull=True)
    if product_ids is not None:
        qs = qs.filter(product_id__in=product_ids)
    out = defaultdict(int)
    for row in qs.values("product_id", "lot_id", "from_location_id").annotate(q=Sum("quantity")):
        out[(row["product_id"], row["lot_id"], row["from_location_id"])] += row["q"]
    return out


def reserved_for_orders(product_ids=None):
    """Units promised to customers but not yet dispatched (per product), for inventory position."""
    qs = SOLine.objects.filter(sales_order__status__in=[SO.ALLOCATED, SO.PICKED, SO.PACKED])
    if product_ids is not None:
        qs = qs.filter(product_id__in=product_ids)
    return {r["product_id"]: r["q"] for r in qs.values("product_id").annotate(q=Sum("quantity"))}


@transaction.atomic
def allocate(so, user):
    """Reserve stock for every line and create a pick list.

    FEFO: lots expiring first are picked first; lots without an expiry date come after, oldest
    first (FIFO). Only storage bins are used (not the dock or staging). All-or-nothing: if any
    line is short, nothing is allocated and the shortages are reported.
    """
    so = SalesOrder.objects.select_for_update().get(pk=so.pk)
    if so.status != SO.DRAFT:
        raise ValidationError("Only draft sales orders can be allocated.")
    lines = list(so.lines.select_related("product"))
    if not lines:
        raise ValidationError("The order has no lines.")
    for line in lines:  # lock products so two allocations cannot take the same stock
        Product.objects.select_for_update().get(pk=line.product_id)

    reserved = reserved_in_bins([line.product_id for line in lines])
    bins = {loc.pk: loc for loc in so.warehouse.locations.filter(kind=Location.Kind.STORAGE, is_active=True)}
    plan, shortages, any_expiry = [], [], False

    for line in lines:
        candidates = []
        balances = stock_balances(product=line.product, warehouse=so.warehouse)
        lots = {lot.pk: lot for lot in line.product.lots.filter(pk__in=[k[1] for k in balances if k[1]])}
        today = timezone.localdate()
        for (pid, lot_id, loc_id), qty in balances.items():
            lot = lots.get(lot_id)
            # Never allocate damaged, quarantined or expired stock.
            if lot and (lot.condition != lot.Condition.GOOD or (lot.expiry_date and lot.expiry_date < today)):
                continue
            free = qty - reserved.get((pid, lot_id, loc_id), 0)
            if loc_id in bins and free > 0:
                candidates.append((lot_id, loc_id, free))

        def sort_key(c):
            lot = lots.get(c[0])
            expiry = lot.expiry_date if lot and lot.expiry_date else date.max
            created = lot.created_at if lot else timezone.now()
            return (expiry, created, bins[c[1]].code)

        candidates.sort(key=sort_key)
        any_expiry = any_expiry or any(lot.expiry_date for lot in lots.values())
        need = line.quantity
        for lot_id, loc_id, free in candidates:
            if need == 0:
                break
            take = min(free, need)
            plan.append((line, lot_id, loc_id, take))
            need -= take
        if need:
            shortages.append(f"{line.product.sku}: {line.quantity - need} of {line.quantity} available")

    if shortages:
        raise ValidationError("Not enough free stock in storage bins. " + "; ".join(shortages) + ".")

    pick_list = PickList.objects.create(sales_order=so, created_by=user, method="FEFO" if any_expiry else "FIFO")
    plan.sort(key=lambda p: bins[p[2]].code)  # walking order: by bin code
    PickLine.objects.bulk_create(
        PickLine(pick_list=pick_list, so_line=line, product=line.product, lot_id=lot_id, from_location_id=loc_id,
                 quantity=qty, sequence=i)
        for i, (line, lot_id, loc_id, qty) in enumerate(plan))
    so.status = SO.ALLOCATED
    so.save(update_fields=["status"])
    return pick_list


def _scanned_lot_number(code):
    code = (code or "").strip()
    return code[4:] if code.upper().startswith("LOT:") else code


@transaction.atomic
def confirm_pick(line, user, scanned_code="", scanned_location=""):
    """Storekeeper confirms one pick line by scanning the lot's QR code (and optionally the bin)."""
    line = PickLine.objects.select_for_update(of=("self",)).select_related(
        "pick_list__sales_order__warehouse", "lot", "from_location", "product").get(pk=line.pk)
    pick_list = line.pick_list
    if pick_list.status != PickList.Status.OPEN:
        raise ValidationError("This pick list is no longer open.")
    if line.is_picked:
        raise ValidationError("This line has already been picked.")
    if line.lot and _scanned_lot_number(scanned_code) != line.lot.lot_number:
        raise ValidationError(f"Wrong lot scanned: expected {line.lot.lot_number}, got "
                              f"{_scanned_lot_number(scanned_code) or 'nothing'}.")
    if scanned_location and scanned_location.strip().upper() not in (
            line.from_location.code.upper(), str(line.from_location).upper()):
        raise ValidationError(f"Wrong bin scanned: expected {line.from_location}.")

    staging = staging_location(pick_list.sales_order.warehouse)
    line.movement = record_movement(
        user=user, movement_type=T.PICK, product=line.product, lot=line.lot, quantity=line.quantity,
        from_location=line.from_location, to_location=staging,
        reference=f"{pick_list.sales_order.number} / {pick_list.number}")
    line.picked_by, line.picked_at = user, timezone.now()
    line.save()

    if not pick_list.lines.filter(picked_at__isnull=True).exists():
        pick_list.status, pick_list.completed_at = PickList.Status.COMPLETED, timezone.now()
        pick_list.save(update_fields=["status", "completed_at"])
        so = pick_list.sales_order
        so.status = SO.PICKED
        so.save(update_fields=["status"])
    return line


@transaction.atomic
def cancel_order(so, user):
    so = SalesOrder.objects.select_for_update().get(pk=so.pk)
    if so.status not in (SO.DRAFT, SO.ALLOCATED):
        raise ValidationError("Only orders that have not been picked can be cancelled.")
    open_list = so.pick_lists.filter(status=PickList.Status.OPEN).first()
    if open_list and open_list.lines.filter(picked_at__isnull=False).exists():
        raise ValidationError("Picking has started; finish or return the picked stock first.")
    if open_list:
        open_list.status = PickList.Status.CANCELLED  # releases the reserved stock
        open_list.save(update_fields=["status"])
    so.status = SO.CANCELLED
    so.save(update_fields=["status"])
    return so


@transaction.atomic
def pack(so, user, packages, package_weight_kg=None, packing_notes=""):
    """Warehouse Staff pack a fully picked order; it then appears to Dispatch Staff as ready to ship."""
    so = SalesOrder.objects.select_for_update().get(pk=so.pk)
    if so.status != SO.PICKED:
        raise ValidationError("Only fully picked orders can be packed.")
    if not packages or packages < 1:
        raise ValidationError("Enter the number of packages.")
    so.status, so.packages, so.package_weight_kg = SO.PACKED, packages, package_weight_kg
    so.packing_notes, so.packed_by, so.packed_at = packing_notes, user, timezone.now()
    so.save()
    return so


@transaction.atomic
def create_shipment(so, user, carrier="", tracking_number="", vehicle=""):
    so = SalesOrder.objects.select_for_update().get(pk=so.pk)
    if so.status != SO.PACKED:
        raise ValidationError("Only packed orders can be shipped.")
    if hasattr(so, "shipment"):
        raise ValidationError(f"{so.number} already has shipment {so.shipment.number}.")
    return Shipment.objects.create(sales_order=so, carrier=carrier, tracking_number=tracking_number,
                                   vehicle=vehicle, promised_date=so.promised_date, created_by=user)


@transaction.atomic
def dispatch(shipment, user):
    """Goods leave the warehouse: DISPATCH movements out of staging for everything picked."""
    shipment = Shipment.objects.select_for_update().select_related("sales_order__warehouse").get(pk=shipment.pk)
    if shipment.status != Shipment.Status.CREATED:
        raise ValidationError("This shipment has already been dispatched.")
    so = shipment.sales_order
    staging = staging_location(so.warehouse)
    picked = PickLine.objects.filter(pick_list__sales_order=so, pick_list__status=PickList.Status.COMPLETED)
    for row in picked.values("product_id", "lot_id").annotate(q=Sum("quantity")):
        record_movement(
            user=user, movement_type=T.DISPATCH, product=Product.objects.get(pk=row["product_id"]),
            lot=Lot.objects.get(pk=row["lot_id"]) if row["lot_id"] else None, quantity=row["q"],
            from_location=staging, reference=f"{so.number} / {shipment.number}")
    shipment.status, shipment.dispatched_by, shipment.dispatched_at = Shipment.Status.DISPATCHED, user, timezone.now()
    shipment.save()
    so.status = SO.SHIPPED
    so.save(update_fields=["status"])
    return shipment


@transaction.atomic
def confirm_delivery(shipment, user, delivered_date, received_by_name=""):
    shipment = Shipment.objects.select_for_update().select_related("sales_order").get(pk=shipment.pk)
    if shipment.status != Shipment.Status.DISPATCHED:
        raise ValidationError("Only dispatched shipments can be confirmed as delivered.")
    if delivered_date > timezone.localdate():
        raise ValidationError("The delivery date cannot be in the future.")
    if shipment.dispatched_at and delivered_date < timezone.localtime(shipment.dispatched_at).date():
        raise ValidationError("The delivery date cannot be before the dispatch date.")
    shipment.status, shipment.delivered_date = Shipment.Status.DELIVERED, delivered_date
    shipment.received_by_name, shipment.delivery_confirmed_by = received_by_name, user
    shipment.save()
    so = shipment.sales_order
    so.status = SO.DELIVERED
    so.save(update_fields=["status"])
    return shipment


def late_shipments(priority=None):
    """Shipments not yet delivered whose promised date has passed (used for delivery-delay alerts)."""
    qs = Shipment.objects.filter(~Q(status=Shipment.Status.DELIVERED), promised_date__lt=timezone.localdate())
    if priority:
        qs = qs.filter(sales_order__priority=priority)
    return qs
