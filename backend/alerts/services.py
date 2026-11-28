from .models import Alert


def raise_alert(*, tier, kind, dedup_key, message, product=None, recommended_action="",
                action_payload=None, priority_score=0, related_reference=""):
    """Create an alert, or update the open/acknowledged one with the same dedup_key.

    A merged alert keeps the more severe tier and the higher priority score.
    """
    severity = {Alert.Tier.ADVISORY: 0, Alert.Tier.WARNING: 1, Alert.Tier.CRITICAL: 2}
    existing = (Alert.objects.filter(dedup_key=dedup_key)
                .exclude(status=Alert.Status.RESOLVED).first())
    if existing is None:
        return Alert.objects.create(
            tier=tier, kind=kind, dedup_key=dedup_key, message=message, product=product,
            recommended_action=recommended_action, action_payload=action_payload or {},
            priority_score=priority_score, related_reference=related_reference,
        ), True

    if severity[tier] > severity[existing.tier]:
        existing.tier = tier
    existing.message = message
    existing.recommended_action = recommended_action
    existing.action_payload = action_payload or {}
    existing.priority_score = max(existing.priority_score, priority_score)
    existing.save()
    return existing, False
