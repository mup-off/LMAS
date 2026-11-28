from django.db.models import Count
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import IsManager

from .models import Alert
from .serializers import AlertSerializer

Role = User.Role
K = Alert.Kind

# What each role sees (Managers and Admins see every alert).
ROLE_ALERT_FILTERS = {
    Role.STOREKEEPER: {"tier": Alert.Tier.ADVISORY, "kind__in": [K.EXPIRING_LOT, K.SLOW_MOVING]},
    Role.DISPATCHER: {"kind__in": [K.SHIPMENT_LATE]},
}


def visible_alerts(user):
    qs = Alert.objects.all()
    if user.has_role(Role.MANAGER):
        return qs
    filters = ROLE_ALERT_FILTERS.get(user.role)
    return qs.filter(**filters) if filters else qs.none()


class AlertViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Alert inbox, sorted by priority, filtered to the alerts the user's role handles.

    Alerts are created by the decision engine. Anyone who can see an alert can acknowledge it;
    only Managers resolve them.
    """

    serializer_class = AlertSerializer
    filterset_fields = ["tier", "kind", "status", "product"]
    search_fields = ["message", "product__sku", "related_reference"]
    ordering_fields = ["priority_score", "created_at"]

    def get_queryset(self):
        return visible_alerts(self.request.user).select_related("product", "acknowledged_by", "resolved_by")

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        alert = self.get_object()
        if alert.status == Alert.Status.OPEN:
            alert.status = Alert.Status.ACKNOWLEDGED
            alert.acknowledged_by = request.user
            alert.acknowledged_at = timezone.now()
            alert.save()
        return Response(self.get_serializer(alert).data)

    @action(detail=True, methods=["post"], permission_classes=[IsManager])
    def resolve(self, request, pk=None):
        alert = self.get_object()
        if alert.status != Alert.Status.RESOLVED:
            alert.status = Alert.Status.RESOLVED
            alert.resolved_by = request.user
            alert.resolved_at = timezone.now()
            alert.save()
        return Response(self.get_serializer(alert).data)

    @action(detail=False)
    def summary(self, request):
        """Number of unresolved alerts per tier, for the dashboard badges."""
        counts = (visible_alerts(request.user).exclude(status=Alert.Status.RESOLVED)
                  .values("tier").annotate(count=Count("id")))
        result = {tier: 0 for tier in Alert.Tier.values}
        result.update({row["tier"]: row["count"] for row in counts})
        return Response(result)
