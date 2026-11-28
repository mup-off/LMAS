"""Broadcast each new stock movement to open screens once the database transaction commits."""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from inventory.models import StockMovement

from .consumers import GROUP


def payload(m):
    return {
        "type": "stock.movement", "id": m.pk, "movement_type": m.movement_type,
        "product": m.product_id, "product_sku": m.product.sku, "quantity": m.quantity,
        "lot_number": m.lot.lot_number if m.lot_id else None,
        "from_location": str(m.from_location) if m.from_location_id else None,
        "to_location": str(m.to_location) if m.to_location_id else None,
        "reference": m.reference, "username": m.user.username, "created_at": m.created_at.isoformat(),
    }


@receiver(post_save, sender=StockMovement)
def broadcast_movement(sender, instance, created, **kwargs):
    if not created:
        return
    layer = get_channel_layer()
    if layer is None:
        return
    data = payload(instance)

    def send():
        try:
            async_to_sync(layer.group_send)(GROUP, {"type": "stock.movement", "payload": data})
        except Exception:  # live updates must never break a stock transaction
            pass

    transaction.on_commit(send)
