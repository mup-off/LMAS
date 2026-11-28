from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from config.asgi import application
from inventory.models import StockMovement
from inventory.services import record_movement
from masterdata.models import Location, Product, Warehouse


class LiveEventsTests(TransactionTestCase):
    """TransactionTestCase so on_commit callbacks (which send the events) actually run."""

    def setUp(self):
        self.user = User.objects.create_user("kee", password="pass12345!", role=User.Role.STOREKEEPER)
        self.product = Product.objects.create(sku="SKU-1", name="Milk", category="Food")
        wh = Warehouse.objects.create(code="WH1", name="Main")
        self.dock = Location.objects.create(warehouse=wh, code="DOCK", kind=Location.Kind.RECEIVING)

    def connect(self, token):
        return WebsocketCommunicator(application, f"/ws/events/?token={token}",
                                     headers=[(b"origin", b"http://localhost")])

    def test_movement_is_pushed_to_signed_in_screens(self):
        async def scenario():
            comm = self.connect(str(AccessToken.for_user(self.user)))
            connected, _ = await comm.connect()
            self.assertTrue(connected)
            from channels.db import database_sync_to_async
            await database_sync_to_async(record_movement)(
                user=self.user, movement_type=StockMovement.Type.RECEIVE, product=self.product,
                quantity=12, to_location=self.dock, reference="PO-1")
            event = await comm.receive_json_from(timeout=3)
            await comm.disconnect()
            return event

        event = async_to_sync(scenario)()
        self.assertEqual(event["type"], "stock.movement")
        self.assertEqual((event["product_sku"], event["quantity"], event["movement_type"]), ("SKU-1", 12, "RECEIVE"))
        self.assertEqual(event["to_location"], "WH1/DOCK")

    def test_connection_without_valid_token_is_refused(self):
        async def scenario():
            comm = self.connect("not-a-token")
            connected, code = await comm.connect()
            return connected, code

        connected, code = async_to_sync(scenario)()
        self.assertFalse(connected)
        self.assertEqual(code, 4401)
