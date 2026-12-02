"""AI replenishment: propose orders from the latest assessment, review them, turn them into POs.

A product is proposed for reordering when its inventory position (on hand + on order - reserved)
is at or below its dynamic reorder point, or when Model 3 classes it as High risk and nothing is on
order for it yet.

Quantity (plan Section 5.5): Q = max(EOQ, ROP - position + d * L), at least the supplier's
minimum order quantity.
"""
import math
from collections import defaultdict

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ai_engine.models import Forecast, LeadTimeEstimate, ReorderPolicy, RiskPrediction
from inbound.models import POLine, PurchaseOrder
from inbound.services import on_order_by_product
from inventory.services import stock_balances
from masterdata.models import Product, SupplierProduct, Warehouse
from outbound.services import reserved_for_orders

from .models import Recommendation

S = Recommendation.Status
OPEN = [S.PROPOSED, S.APPROVED]


def _latest(qs, date_field):
    out = {}
    for row in qs.order_by("product_id", f"-{date_field}", "-id"):
        out.setdefault(row.product_id, row)
    return out


def generate():
    """Create recommendations for products that need ordering. Returns the new recommendations.

    Products that already have an open (proposed or approved) recommendation are skipped, so running
    this after every AI assessment does not create duplicates.
    """
    products = {p.pk: p for p in Product.objects.filter(is_active=True)}
    policies = _latest(ReorderPolicy.objects.filter(product__in=products), "calculated_on")
    risks = _latest(RiskPrediction.objects.filter(product__in=products), "date")
    forecasts = _latest(Forecast.objects.filter(product__in=products), "forecast_date")
    leads = _latest(LeadTimeEstimate.objects.filter(product__in=products), "order_date")
    open_ids = set(Recommendation.objects.filter(status__in=OPEN).values_list("product_id", flat=True))
    on_hand = defaultdict(int)
    for (pid, _, _), qty in stock_balances().items():
        on_hand[pid] += qty
    on_order, reserved = on_order_by_product(), reserved_for_orders()

    created = []
    for pid, product in products.items():
        policy = policies.get(pid)
        if policy is None or pid in open_ids:
            continue
        risk = risks.get(pid)
        position = on_hand[pid] + on_order.get(pid, 0) - reserved.get(pid, 0)
        high = risk is not None and risk.risk_class == "High"
        below = position <= policy.reorder_point
        # High risk alone triggers a proposal only when nothing is on order yet: if stock is already
        # coming, ordering more would double up (an expedite alert is the right response instead).
        if not (below or (high and on_order.get(pid, 0) == 0)):
            continue
        offer = (SupplierProduct.objects.select_related("supplier")
                 .filter(product=product, supplier__is_active=True)
                 .order_by("-is_preferred", "promised_lead_time_days").first())
        if offer is None:
            continue

        d, L = policy.avg_daily_demand, policy.avg_lead_time_days
        qty = max(policy.order_quantity, math.ceil(policy.reorder_point - position + d * L), offer.min_order_qty, 1)
        reasons = []
        if below:
            reasons.append(f"Inventory position {position:,} is at or below the reorder point {policy.reorder_point:,.0f}.")
        if high:
            p_high = risk.probabilities.get("High")
            reasons.append(f"Model 3 predicts High stockout risk" + (f" ({p_high:.0%})." if p_high is not None else "."))
        days_left = on_hand[pid] / d if d > 0 else None
        if days_left is not None:
            reasons.append(f"About {days_left:.1f} days of stock left; supplier lead time about {L:.1f} days.")
        # Urgency: the less cover compared with the lead time, the higher; High risk adds weight.
        cover_gap = (L - (days_left or 0)) if days_left is not None else 0
        priority = round(max(cover_gap, 0) + (5 if high else 0) + (2 if below else 0), 2)

        f, lt = forecasts.get(pid), leads.get(pid)
        created.append(Recommendation.objects.create(
            product=product, supplier=offer.supplier, suggested_quantity=qty, reason=" ".join(reasons),
            stock_on_hand=on_hand[pid], on_order=on_order.get(pid, 0), reserved=reserved.get(pid, 0),
            inventory_position=position, reorder_point=policy.reorder_point, safety_stock=policy.safety_stock,
            forecast_7d=f.predicted_demand if f else None, lead_time_days=lt.predicted_lead_time_days if lt else L,
            risk_class=risk.risk_class if risk else "",
            risk_probability=risk.probabilities.get("High") if risk else None, priority=priority,
        ))
    return created


@transaction.atomic
def review(rec, user, approve, quantity=None, note=""):
    """Logistics Manager approves (optionally changing the quantity) or rejects a proposal."""
    rec = Recommendation.objects.select_for_update().get(pk=rec.pk)
    if rec.status != S.PROPOSED:
        raise ValidationError("Only proposed recommendations can be reviewed.")
    if approve:
        rec.status = S.APPROVED
        rec.approved_quantity = quantity or rec.suggested_quantity
    else:
        rec.status = S.REJECTED
    rec.reviewed_by, rec.reviewed_at, rec.review_note = user, timezone.now(), note
    rec.save()
    return rec


@transaction.atomic
def create_purchase_orders(recs, user):
    """Procurement Officer turns approved recommendations into draft POs, one per supplier."""
    recs = list(Recommendation.objects.select_for_update().select_related("supplier", "product")
                .filter(pk__in=[r.pk for r in recs]))
    not_ready = [r.product.sku for r in recs if r.status != S.APPROVED]
    if not_ready:
        raise ValidationError(f"Only approved recommendations can be ordered: {', '.join(not_ready)}.")
    if not recs:
        raise ValidationError("Select at least one approved recommendation.")
    warehouse = Warehouse.objects.filter(is_active=True).first()
    by_supplier = defaultdict(list)
    for r in recs:
        by_supplier[r.supplier].append(r)

    orders = []
    now = timezone.now()
    for supplier, items in by_supplier.items():
        po = PurchaseOrder.objects.create(
            supplier=supplier, warehouse=warehouse, created_by=user,
            notes="Created from AI replenishment recommendations: "
                  + ", ".join(f"{r.product.sku} ({r.quantity})" for r in items))
        offers = {sp.product_id: sp for sp in SupplierProduct.objects.filter(
            supplier=supplier, product__in=[r.product_id for r in items])}
        for r in items:
            POLine.objects.create(purchase_order=po, product=r.product, quantity_ordered=r.quantity,
                                  unit_price=offers[r.product_id].unit_price if r.product_id in offers else 0)
            r.status, r.purchase_order, r.ordered_by, r.ordered_at = S.ORDERED, po, user, now
            r.save()
        orders.append(po)
    return orders
