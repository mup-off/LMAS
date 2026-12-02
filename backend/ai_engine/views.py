from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import AdminWrite, IsAdmin, IsManager
from rest_framework.decorators import action
from system import audit
from inventory.services import stock_balances
from masterdata.models import Product

from . import pipeline, registry
from .models import DemandHistory, Forecast, LeadTimeEstimate, ModelVersion, ReorderPolicy, RiskPrediction
from .serializers import (
    AssessRequestSerializer, DemandHistorySerializer, ForecastSerializer, LeadTimeEstimateSerializer,
    ModelVersionSerializer, PredictRequestSerializer, ReorderPolicySerializer, RiskPredictionSerializer,
)

Role = User.Role

# AI results are for Managers and Admins (Admin passes every role check).


class ModelVersionViewSet(viewsets.ReadOnlyModelViewSet):
    """Registered AI models with their features and evaluation metrics. Admin can switch the active version."""

    queryset = ModelVersion.objects.all()
    serializer_class = ModelVersionSerializer
    filterset_fields = ["kind", "is_active"]
    permission_classes = [IsManager]

    @action(detail=True, methods=["post"], permission_classes=[IsAdmin])
    def activate(self, request, pk=None):
        """Make this version the one used for predictions (the previous one is kept, inactive)."""
        mv = self.get_object()
        ModelVersion.objects.filter(kind=mv.kind, is_active=True).exclude(pk=mv.pk).update(is_active=False)
        if not mv.is_active:
            mv.is_active = True
            mv.save(update_fields=["is_active"])
            audit.log(request, audit.Action.UPDATE, mv, {"is_active": {"from": False, "to": True}})
        return Response(self.get_serializer(mv).data)


class DemandHistoryViewSet(viewsets.ModelViewSet):
    queryset = DemandHistory.objects.select_related("product")
    serializer_class = DemandHistorySerializer
    permission_classes = [IsManager, AdminWrite]
    filterset_fields = {"product": ["exact"], "date": ["gte", "lte", "exact"]}


class ForecastViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Forecast.objects.select_related("product")
    serializer_class = ForecastSerializer
    permission_classes = [IsManager]
    filterset_fields = {"product": ["exact"], "forecast_date": ["gte", "lte", "exact"]}


class LeadTimeEstimateViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = LeadTimeEstimate.objects.select_related("product", "supplier")
    serializer_class = LeadTimeEstimateSerializer
    permission_classes = [IsManager]
    filterset_fields = ["product", "supplier"]


class RiskPredictionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = RiskPrediction.objects.select_related("product")
    serializer_class = RiskPredictionSerializer
    permission_classes = [IsManager]
    filterset_fields = {"product": ["exact"], "risk_class": ["exact"], "date": ["gte", "lte", "exact"]}


class ReorderPolicyViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ReorderPolicy.objects.select_related("product")
    serializer_class = ReorderPolicySerializer
    permission_classes = [IsManager]
    filterset_fields = ["product", "method"]


def _latest_by_product(queryset, date_field):
    """Most recent row per product (one query; fine for hundreds of products)."""
    latest = {}
    for row in queryset.order_by("product_id", f"-{date_field}", "-id"):
        latest.setdefault(row.product_id, row)
    return latest


class OverviewView(APIView):
    """One row per active product with its stock and latest AI results (for the dashboard)."""

    permission_classes = [IsManager]

    @extend_schema(responses=dict)
    def get(self, request):
        products = list(Product.objects.filter(is_active=True).order_by("sku"))
        stock = {}
        for (product_id, _, _), qty in stock_balances().items():
            stock[product_id] = stock.get(product_id, 0) + qty
        forecasts = _latest_by_product(Forecast.objects.all(), "forecast_date")
        policies = _latest_by_product(ReorderPolicy.objects.all(), "calculated_on")
        leads = _latest_by_product(LeadTimeEstimate.objects.select_related("supplier"), "order_date")
        risks = _latest_by_product(RiskPrediction.objects.all(), "date")

        from inbound.services import on_order_by_product
        from outbound.services import reserved_for_orders

        on_order, reserved = on_order_by_product(), reserved_for_orders()

        rows = []
        for p in products:
            f, pol, lt, r = forecasts.get(p.pk), policies.get(p.pk), leads.get(p.pk), risks.get(p.pk)
            on_hand = stock.get(p.pk, 0)
            position = on_hand + on_order.get(p.pk, 0) - reserved.get(p.pk, 0)
            daily = f.daily_demand if f else None
            rows.append({
                "id": p.pk, "sku": p.sku, "name": p.name, "category": p.category, "abc_class": p.abc_class,
                "stock_on_hand": on_hand,
                "on_order": on_order.get(p.pk, 0),
                "reserved": reserved.get(p.pk, 0),
                "inventory_position": position,
                "days_of_cover": round(on_hand / daily, 1) if daily else None,
                "forecast_date": f.forecast_date if f else None,
                "predicted_demand_7d": round(f.predicted_demand, 1) if f else None,
                "p10_7d": round(f.p10, 1) if f and f.p10 is not None else None,
                "p90_7d": round(f.p90, 1) if f and f.p90 is not None else None,
                "supplier": lt.supplier.code if lt else None,
                "promised_lead_time_days": lt.promised_lead_time_days if lt else None,
                "predicted_lead_time_days": round(lt.predicted_lead_time_days, 1) if lt else None,
                "p90_lead_time_days": round(lt.p90_lead_time_days, 1) if lt and lt.p90_lead_time_days else None,
                "safety_stock": round(pol.safety_stock) if pol else None,
                "reorder_point": round(pol.reorder_point) if pol else None,
                "order_quantity": pol.order_quantity if pol else None,
                # Reorder decisions use inventory position, so stock already on order is not ordered twice.
                "below_reorder_point": bool(pol and position <= pol.reorder_point),
                "below_safety_stock": bool(pol and on_hand < pol.safety_stock),
                "risk_class": r.risk_class if r else None,
                "risk_probabilities": r.probabilities if r else None,
            })
        return Response(rows)


class KnownProductsView(APIView):
    """SKUs and categories the AI models were trained on. Other SKUs still get predictions,
    but without product-specific knowledge, so they are less accurate until retraining."""

    permission_classes = [IsManager]

    @extend_schema(responses=dict)
    def get(self, request):
        try:
            demand = registry.known_categories(ModelVersion.Kind.DEMAND)
            lead = registry.known_categories(ModelVersion.Kind.LEAD_TIME)
        except registry.ModelNotAvailable as exc:
            return Response({"detail": str(exc)}, status=503)
        return Response({
            "skus": demand.get("product_id", []),
            "categories": demand.get("product_category", []),
            "suppliers": lead.get("supplier_id", []),
        })


class PredictView(APIView):
    """Call one model directly with raw feature values (for testing and the dashboard)."""

    permission_classes = [IsManager]

    predictors = {
        "demand": registry.predict_demand,
        "lead-time": registry.predict_lead_time,
        "risk": registry.predict_risk,
    }

    @extend_schema(request=PredictRequestSerializer, responses=dict)
    def post(self, request, model):
        if model not in self.predictors:
            return Response({"detail": f"Unknown model '{model}'."}, status=404)
        body = PredictRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            mv, predictions = self.predictors[model](body.validated_data["rows"])
        except registry.FeatureError as exc:
            return Response({"detail": str(exc)}, status=400)
        except registry.ModelNotAvailable as exc:
            return Response({"detail": str(exc)}, status=503)
        return Response({"model_version": mv.pk, "model": mv.name, "predictions": predictions})


class AssessView(APIView):
    """Run the full AI workflow (Models 1 → 2 → reorder policy → 3) and store the results."""

    permission_classes = [IsManager]

    @extend_schema(request=AssessRequestSerializer, responses=dict)
    def post(self, request):
        body = AssessRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        product_id = body.validated_data.get("product")
        products = Product.objects.filter(is_active=True)
        if product_id is not None:
            products = products.filter(pk=product_id)
            if not products.exists():
                return Response({"detail": "Product not found."}, status=404)

        results, errors = [], []
        for product in products:
            as_of = body.validated_data.get("as_of") or pipeline.latest_demand_date(product)
            if as_of is None:
                errors.append({"product": product.sku, "error": "No demand history."})
                continue
            try:
                results.append(pipeline.assess_product(product, as_of))
            except (pipeline.PipelineError, registry.FeatureError) as exc:
                errors.append({"product": product.sku, "error": str(exc)})
            except registry.ModelNotAvailable as exc:
                return Response({"detail": str(exc)}, status=503)
        # Refresh replenishment proposals from the new results (Logistics Manager reviews them).
        from replenishment.services import generate
        proposed = len(generate()) if results else 0
        audit.log(request, audit.Action.RUN, object_type="ai_engine.Assessment",
                  changes={"assessed": len(results), "failed": len(errors), "proposed": proposed})
        code = status.HTTP_200_OK if results or not errors else status.HTTP_400_BAD_REQUEST
        return Response({"results": results, "errors": errors, "recommendations_created": proposed}, status=code)
