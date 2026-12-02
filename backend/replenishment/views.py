from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import HasRole
from system import audit

from . import services
from .models import Recommendation

Role = User.Role
CanSee = HasRole.of(Role.MANAGER, Role.PROCUREMENT)
Managers = HasRole.of(Role.MANAGER)
Procurement = HasRole.of(Role.PROCUREMENT)


class RecommendationSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    supplier_code = serializers.CharField(source="supplier.code", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    reviewed_by_username = serializers.CharField(source="reviewed_by.username", read_only=True, default=None)
    ordered_by_username = serializers.CharField(source="ordered_by.username", read_only=True, default=None)
    po_number = serializers.CharField(source="purchase_order.number", read_only=True, default=None)

    class Meta:
        model = Recommendation
        fields = "__all__"


class ReviewSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, required=False, help_text="Approved quantity (default: suggested)")
    note = serializers.CharField(required=False, allow_blank=True, default="")


class OrderSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), min_length=1)


class RecommendationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """AI replenishment recommendations.

    Logistics Manager: refresh, approve (optionally changing the quantity) or reject.
    Procurement Officer: view them, and turn approved ones into purchase orders (one per supplier).
    """

    serializer_class = RecommendationSerializer
    permission_classes = [CanSee]
    filterset_fields = ["status", "product", "supplier", "risk_class"]
    search_fields = ["product__sku", "product__name", "supplier__code"]

    def get_queryset(self):
        return Recommendation.objects.select_related(
            "product", "supplier", "reviewed_by", "ordered_by", "purchase_order")

    @action(detail=False, methods=["post"], permission_classes=[Managers])
    def generate(self, request):
        """Propose orders from the latest AI assessment (skips products with an open recommendation)."""
        created = services.generate()
        if created:
            audit.log(request, audit.Action.RUN, object_type="replenishment.Generate",
                      changes={"created": len(created)})
        return Response({"created": len(created)})

    def _review(self, request, approve):
        body = ReviewSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            rec = services.review(self.get_object(), request.user, approve, **body.validated_data)
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=400)
        audit.log(request, audit.Action.APPROVE if approve else audit.Action.REJECT, rec,
                  {"quantity": rec.quantity, "note": rec.review_note})
        return Response(self.get_serializer(rec).data)

    @extend_schema(request=ReviewSerializer, responses=RecommendationSerializer)
    @action(detail=True, methods=["post"], permission_classes=[Managers])
    def approve(self, request, pk=None):
        return self._review(request, True)

    @extend_schema(request=ReviewSerializer, responses=RecommendationSerializer)
    @action(detail=True, methods=["post"], permission_classes=[Managers])
    def reject(self, request, pk=None):
        return self._review(request, False)

    @extend_schema(request=OrderSerializer, responses=dict)
    @action(detail=False, methods=["post"], url_path="create-orders", permission_classes=[Procurement])
    def create_orders(self, request):
        """Turn approved recommendations into draft purchase orders, one per supplier."""
        body = OrderSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        recs = Recommendation.objects.filter(pk__in=body.validated_data["ids"])
        try:
            orders = services.create_purchase_orders(recs, request.user)
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=400)
        for po in orders:
            audit.log(request, audit.Action.CREATE, po, {"from": "replenishment recommendations"})
        return Response({"purchase_orders": [{"id": po.id, "number": po.number} for po in orders]}, status=201)
