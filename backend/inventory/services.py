"""Stock ledger operations. All stock changes must go through record_movement()."""
from collections import defaultdict

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from masterdata.models import Product

from .models import StockMovement


def stock_balances(product=None, lot=None, location=None, warehouse=None):
    """Stock on hand per (product, lot, location), calculated from the ledger.

    Returns a dict {(product_id, lot_id, location_id): quantity}, omitting zero balances.
    """
    qs = StockMovement.objects.all()
    if product is not None:
        qs = qs.filter(product=product)
    if lot is not None:
        qs = qs.filter(lot=lot)

    inflow = qs.filter(to_location__isnull=False)
    outflow = qs.filter(from_location__isnull=False)
    if location is not None:
        inflow, outflow = inflow.filter(to_location=location), outflow.filter(from_location=location)
    if warehouse is not None:
        inflow = inflow.filter(to_location__warehouse=warehouse)
        outflow = outflow.filter(from_location__warehouse=warehouse)

    balances = defaultdict(int)
    for row in inflow.values("product_id", "lot_id", "to_location_id").annotate(q=Sum("quantity")):
        balances[(row["product_id"], row["lot_id"], row["to_location_id"])] += row["q"]
    for row in outflow.values("product_id", "lot_id", "from_location_id").annotate(q=Sum("quantity")):
        balances[(row["product_id"], row["lot_id"], row["from_location_id"])] -= row["q"]
    return {key: qty for key, qty in balances.items() if qty != 0}


def _units(n, product):
    unit = product.unit or "unit"
    return f"{n} {unit}" if n == 1 or unit != "unit" else f"{n} units"


def stock_on_hand(product, location=None, lot=None, warehouse=None):
    """Total quantity of a product (optionally at one location, lot or warehouse)."""
    return sum(stock_balances(product=product, lot=lot, location=location, warehouse=warehouse).values())


@transaction.atomic
def record_movement(*, user, movement_type, product, quantity, lot=None,
                    from_location=None, to_location=None, reference="", reason_code="", note=""):
    """Validate and append one movement to the ledger.

    The product row is locked so two users cannot take the same stock at the same time.
    """
    Product.objects.select_for_update().get(pk=product.pk)

    movement = StockMovement(
        user=user, movement_type=movement_type, product=product, lot=lot, quantity=quantity,
        from_location=from_location, to_location=to_location,
        reference=reference, reason_code=reason_code, note=note,
    )
    movement.full_clean()

    if from_location is not None:
        # Match the lot exactly: a movement without a lot can only use stock that has no lot.
        key = (product.pk, lot.pk if lot else None, from_location.pk)
        available = stock_balances(product=product, location=from_location).get(key, 0)
        if quantity > available:
            lot_text = f" (lot {lot.lot_number})" if lot else ""
            raise ValidationError(
                {"quantity": f"Only {_units(available, product)} of {product.sku}{lot_text} available at "
                             f"{from_location}; {quantity} requested."}
            )

    movement.save()
    return movement


def _apply_adjustment(adj, user):
    from .models import AdjustmentRequest

    increase = adj.direction == AdjustmentRequest.Direction.INCREASE
    return record_movement(
        user=user, movement_type=StockMovement.Type.ADJUST, product=adj.product, lot=adj.lot,
        quantity=adj.quantity,
        to_location=adj.location if increase else None,
        from_location=None if increase else adj.location,
        reference=f"ADJ-{adj.pk}", reason_code=adj.reason_code, note=adj.note,
    )


@transaction.atomic
def request_adjustment(*, user, product, location, direction, quantity, reason_code, lot=None, note=""):
    """Create an adjustment request; apply it immediately if it is within the approval threshold."""
    from django.utils import timezone

    from system.models import SystemSettings

    from .models import AdjustmentRequest

    if reason_code not in AdjustmentRequest.REASONS:
        raise ValidationError({"reason_code": f"Use one of: {', '.join(AdjustmentRequest.REASONS)}."})
    adj = AdjustmentRequest.objects.create(
        requested_by=user, product=product, lot=lot, location=location, direction=direction,
        quantity=quantity, reason_code=reason_code, note=note,
    )
    if quantity <= SystemSettings.get().adjustment_approval_threshold:
        adj.movement = _apply_adjustment(adj, user)
        adj.status, adj.auto_approved, adj.reviewed_at = AdjustmentRequest.Status.APPLIED, True, timezone.now()
        adj.save()
    elif direction == AdjustmentRequest.Direction.DECREASE:
        # Check now that the stock exists, so the Manager is not asked to approve something impossible.
        key = (product.pk, lot.pk if lot else None, location.pk)
        available = stock_balances(product=product, location=location).get(key, 0)
        if quantity > available:
            lot_text = f" (lot {lot.lot_number})" if lot else ""
            raise ValidationError({"quantity": f"Only {_units(available, product)} of {product.sku}{lot_text} "
                                               f"available at {location}; {quantity} requested."})
    return adj


@transaction.atomic
def review_adjustment(adj, *, user, approve, note=""):
    """Manager approves (applies) or rejects a pending adjustment."""
    from django.utils import timezone

    from .models import AdjustmentRequest

    adj = AdjustmentRequest.objects.select_for_update().get(pk=adj.pk)
    if adj.status != AdjustmentRequest.Status.PENDING:
        raise ValidationError("This adjustment has already been reviewed.")
    if adj.requested_by_id == user.pk and not user.has_role("ADMIN"):
        raise ValidationError("You cannot approve your own adjustment.")
    if approve:
        adj.movement = _apply_adjustment(adj, user)
        adj.status = AdjustmentRequest.Status.APPLIED
    else:
        adj.status = AdjustmentRequest.Status.REJECTED
    adj.reviewed_by, adj.reviewed_at, adj.review_note = user, timezone.now(), note
    adj.save()
    return adj
