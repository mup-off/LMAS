from rest_framework import generics, serializers, viewsets

from accounts.permissions import IsAdmin, ReadAnyWriteRoles

from . import audit
from .models import AuditLog, SystemSettings


class SystemSettingsSerializer(serializers.ModelSerializer):
    updated_by_username = serializers.CharField(source="updated_by.username", read_only=True, default=None)

    class Meta:
        model = SystemSettings
        exclude = ["id"]
        read_only_fields = ["updated_at", "updated_by"]


class SystemSettingsView(generics.RetrieveUpdateAPIView):
    """System parameters. Everyone can read them; only the Admin can change them."""

    serializer_class = SystemSettingsSerializer
    permission_classes = [ReadAnyWriteRoles.of("ADMIN")]

    def get_object(self):
        return SystemSettings.get()

    def perform_update(self, serializer):
        before = audit.snapshot(serializer.instance)
        serializer.save(updated_by=self.request.user)
        after = audit.snapshot(serializer.instance)
        diff = {k: {"from": before[k], "to": v} for k, v in after.items()
                if k not in ("updated_at", "updated_by") and before.get(k) != v}
        if diff:
            audit.log(self.request, audit.Action.UPDATE, serializer.instance, diff)


class AuditLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = ["id", "created_at", "user", "username", "action", "object_type", "object_id",
                  "object_repr", "changes", "ip_address"]


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Audit log (Admin only)."""

    queryset = AuditLog.objects.select_related("user")
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdmin]
    filterset_fields = {"user": ["exact"], "action": ["exact"], "object_type": ["exact"],
                        "created_at": ["gte", "lte"]}
    search_fields = ["object_repr", "object_type", "user__username"]
