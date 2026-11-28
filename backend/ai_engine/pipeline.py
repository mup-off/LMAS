"""The AI workflow for one product (plan Sections 3.2 and 5.3):

    demand history ──► Model 1 (demand) ─┐
    supplier       ──► Model 2 (lead time) ─┼─► safety stock / ROP / EOQ ─► Model 3 (risk)
    stock ledger   ─────────────────────────┘
"""
import math
from dataclasses import asdict, dataclass
from datetime import date, timedelta

from django.db import transaction

from inventory.services import stock_on_hand
from masterdata.models import Product, SupplierProduct
from system.models import SystemSettings

from . import registry
from .models import DemandHistory, Forecast, LeadTimeEstimate, ReorderPolicy, RiskPrediction

# Default z values per ABC class (plan Section 5.3); the live values come from SystemSettings.
SERVICE_LEVEL_Z = {"A": 2.05, "B": 1.65, "C": 1.28}

# Normal-distribution constants used to turn ranges into standard deviations.
Z_P10_TO_P90 = 2.5631  # P90 - P10 = 2.5631 standard deviations
Z_P90 = 1.2816         # P90 - mean = 1.2816 standard deviations

# Rolling means and lags use the days *before* the forecast date (shift(1) in pandas).
# Change to True if the training notebook included the current day in mean_7 / mean_14.
ROLLING_INCLUDES_TODAY = False

FORECAST_HORIZON_DAYS = 7
NO_DEMAND_COVER_DAYS = 999.0  # days of cover reported when forecast demand is zero


class PipelineError(Exception):
    pass


# ---------------------------------------------------------------- feature builders

def demand_features(product: Product, as_of: date):
    """Model 1 inputs for `product` on `as_of`, built from DemandHistory."""
    start = as_of - timedelta(days=14)
    history = dict(
        DemandHistory.objects.filter(product=product, date__range=(start, as_of))
        .values_list("date", "quantity")
    )
    today = DemandHistory.objects.filter(product=product, date=as_of).first()
    if today is None:
        raise PipelineError(f"No demand recorded for {product.sku} on {as_of}.")

    def qty(d):
        return history.get(d)  # None becomes NaN; the model's imputer fills it

    def mean_of(days):
        end = as_of if ROLLING_INCLUDES_TODAY else as_of - timedelta(days=1)
        values = [history.get(end - timedelta(days=i)) for i in range(days)]
        values = [v for v in values if v is not None]
        return sum(values) / len(values) if values else None

    return {
        "product_id": product.sku,
        "product_category": product.category,
        "promotion_flag": int(today.promotion_flag),
        "actual_demand_qty": today.quantity,
        "lag_1": qty(as_of - timedelta(days=1)),
        "lag_7": qty(as_of - timedelta(days=7)),
        "mean_7": mean_of(7),
        "mean_14": mean_of(14),
        "day_of_week": as_of.weekday(),  # Monday = 0, same as pandas dt.dayofweek
        "month": as_of.month,
        "day_of_year": as_of.timetuple().tm_yday,
    }


def lead_time_features(supplier_product: SupplierProduct, order_date: date, promotion_flag: int):
    """Model 2 inputs for an order placed with this supplier on `order_date`."""
    return {
        "supplier_id": supplier_product.supplier.code,
        "expected_supplier_lead_time_days": supplier_product.promised_lead_time_days,
        "product_id": supplier_product.product.sku,
        "product_category": supplier_product.product.category,
        "promotion_flag": promotion_flag,
        "order_month": order_date.month,
        "order_day_of_week": order_date.weekday(),
    }


def choose_supplier(product: Product):
    sp = (SupplierProduct.objects.select_related("supplier", "product")
          .filter(product=product, supplier__is_active=True)
          .order_by("-is_preferred", "promised_lead_time_days").first())
    if sp is None:
        raise PipelineError(f"{product.sku} has no active supplier.")
    return sp


# ---------------------------------------------------------------- inventory policy

@dataclass
class PolicyResult:
    avg_daily_demand: float
    demand_std: float
    avg_lead_time_days: float
    lead_time_std: float
    service_level_z: float
    safety_stock: float
    reorder_point: float
    order_quantity: int


def calculate_policy(*, predicted_7d, p10_7d, p90_7d, lead_time, p90_lead_time,
                     abc_class, ordering_cost, holding_cost, min_order_qty, z=None):
    """Safety stock, reorder point and EOQ (plan Section 5.3)."""
    d = predicted_7d / FORECAST_HORIZON_DAYS
    sigma_d = max(p90_7d - p10_7d, 0) / Z_P10_TO_P90 / math.sqrt(FORECAST_HORIZON_DAYS)
    L = lead_time
    sigma_L = max(p90_lead_time - lead_time, 0) / Z_P90
    if z is None:
        z = SERVICE_LEVEL_Z.get(abc_class, SERVICE_LEVEL_Z["C"])

    safety_stock = z * math.sqrt(L * sigma_d ** 2 + d ** 2 * sigma_L ** 2)
    reorder_point = d * L + safety_stock

    annual_demand = d * 365
    if ordering_cost > 0 and holding_cost > 0 and annual_demand > 0:
        eoq = math.sqrt(2 * annual_demand * ordering_cost / holding_cost)
    else:
        eoq = d * 30  # no cost data yet: order about one month of demand
    order_quantity = max(math.ceil(eoq), min_order_qty, 1)

    return PolicyResult(d, sigma_d, L, sigma_L, z, safety_stock, reorder_point, order_quantity)


# ---------------------------------------------------------------- full workflow

@transaction.atomic
def assess_product(product: Product, as_of: date):
    """Run Models 1 → 2 → policy → 3 for one product and store every result."""
    features_1 = demand_features(product, as_of)
    mv1, [demand] = registry.predict_demand([features_1])
    forecast, _ = Forecast.objects.update_or_create(
        product=product, forecast_date=as_of, model_version=mv1,
        defaults={"horizon_days": FORECAST_HORIZON_DAYS, "predicted_demand": demand["predicted_demand"],
                  "p10": demand["p10"], "p90": demand["p90"]},
    )

    sp = choose_supplier(product)
    order_date = as_of + timedelta(days=1)
    mv2, [lead] = registry.predict_lead_time(
        [lead_time_features(sp, order_date, features_1["promotion_flag"])])
    lead_estimate = LeadTimeEstimate.objects.create(
        supplier=sp.supplier, product=product, order_date=order_date,
        promised_lead_time_days=sp.promised_lead_time_days, model_version=mv2, **lead,
    )

    system = SystemSettings.get()
    ordering_cost = float(product.ordering_cost) or float(system.default_ordering_cost)
    holding_cost = float(product.holding_cost_per_year) or float(product.unit_cost) * system.holding_cost_rate
    policy = calculate_policy(
        predicted_7d=demand["predicted_demand"], p10_7d=demand["p10"], p90_7d=demand["p90"],
        lead_time=lead["predicted_lead_time_days"], p90_lead_time=lead["p90_lead_time_days"],
        abc_class=product.abc_class, ordering_cost=ordering_cost, holding_cost=holding_cost,
        min_order_qty=sp.min_order_qty, z=system.z_for(product.abc_class),
    )
    reorder_policy = ReorderPolicy.objects.create(
        product=product, calculated_on=as_of, method=ReorderPolicy.Method.DYNAMIC, **asdict(policy),
    )

    closing_stock = stock_on_hand(product)
    cover = (closing_stock / policy.avg_daily_demand) if policy.avg_daily_demand > 0 else NO_DEMAND_COVER_DAYS
    features_3 = {
        "closing_stock": closing_stock,
        "predicted_demand_next_7_days": demand["predicted_demand"],
        "expected_supplier_lead_time_days": lead["predicted_lead_time_days"],
        "safety_stock_estimate": policy.safety_stock,
        "days_of_stock_cover": cover,
        "supplier_id": sp.supplier.code,
        "product_category": product.category,
        "promotion_flag": features_1["promotion_flag"],
    }
    mv3, [risk] = registry.predict_risk([features_3])
    risk_prediction = RiskPrediction.objects.create(
        product=product, date=as_of, model_version=mv3, features=features_3, **risk,
    )

    return {
        "product": product.sku,
        "as_of": as_of,
        "supplier": sp.supplier.code,
        "closing_stock": closing_stock,
        "days_of_stock_cover": round(cover, 1),
        "forecast": {"id": forecast.pk, **{k: round(v, 1) for k, v in demand.items()}},
        "lead_time": {"id": lead_estimate.pk, "promised": sp.promised_lead_time_days,
                      **{k: round(v, 2) for k, v in lead.items()}},
        "policy": {"id": reorder_policy.pk, **{k: round(v, 2) if isinstance(v, float) else v
                                               for k, v in asdict(policy).items()}},
        "risk": {"id": risk_prediction.pk, **risk},
    }


def latest_demand_date(product: Product):
    return DemandHistory.objects.filter(product=product).order_by("-date").values_list("date", flat=True).first()
