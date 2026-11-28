"""Audit logging helpers."""
from decimal import Decimal

from django.forms.models import model_to_dict

from .models import AuditLog

Action = AuditLog.Action


def _client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    return (forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR")) or None


def _jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def snapshot(obj):
    """Field values of a model instance (passwords excluded)."""
    data = model_to_dict(obj)
    data.pop("password", None)
    return {k: _jsonable(v) for k, v in data.items()}


def log(request, action, obj=None, changes=None, user=None, object_type=None):
    return AuditLog.objects.create(
        user=user or (request.user if request and request.user.is_authenticated else None),
        action=action,
        object_type=object_type or (obj._meta.label if obj is not None else ""),
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        object_repr=str(obj)[:200] if obj is not None else "",
        changes=changes or {},
        ip_address=_client_ip(request),
    )


class AuditedViewSetMixin:
    """Add to a ModelViewSet to record create, update and delete in the audit log."""

    def perform_create(self, serializer):
        super().perform_create(serializer)
        log(self.request, Action.CREATE, serializer.instance, {"after": snapshot(serializer.instance)})

    def perform_update(self, serializer):
        before = snapshot(serializer.instance)
        super().perform_update(serializer)
        after = snapshot(serializer.instance)
        diff = {k: {"from": before.get(k), "to": v} for k, v in after.items() if before.get(k) != v}
        if diff:
            log(self.request, Action.UPDATE, serializer.instance, diff)

    def perform_destroy(self, instance):
        log(self.request, Action.DELETE, instance, {"before": snapshot(instance)})
        super().perform_destroy(instance)
