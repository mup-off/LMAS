"""WebSocket endpoint /ws/events/?token=<JWT access token>.

Every signed-in screen joins the "stock" group and receives one message per stock movement.
"""
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

GROUP = "stock"


@database_sync_to_async
def user_from_token(token):
    from django.contrib.auth import get_user_model
    from rest_framework_simplejwt.exceptions import TokenError
    from rest_framework_simplejwt.tokens import AccessToken

    try:
        user_id = AccessToken(token)["user_id"]
    except (TokenError, KeyError):
        return None
    return get_user_model().objects.filter(pk=user_id, is_active=True).first()


class EventsConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        token = parse_qs(self.scope["query_string"].decode()).get("token", [""])[0]
        self.user = await user_from_token(token)
        if self.user is None:
            await self.close(code=4401)  # not signed in
            return
        if not self.user.is_internal:
            await self.close(code=4403)  # supplier accounts do not receive stock movements
            return
        await self.channel_layer.group_add(GROUP, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(GROUP, self.channel_name)

    async def stock_movement(self, event):
        await self.send_json(event["payload"])
