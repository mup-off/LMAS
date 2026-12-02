from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User
from masterdata.models import Location, Product, Warehouse

from .models import Lot, StockMovement
from .services import record_movement, stock_on_hand

T = StockMovement.Type


class LedgerTestBase(APITestCase):
    def setUp(self):
        self.manager = User.objects.create_user("manager", password="pass12345!", role=User.Role.MANAGER)
        self.dispatcher = User.objects.create_user("dispatch", password="pass12345!", role=User.Role.DISPATCHER)
        self.keeper = User.objects.create_user("keeper", password="pass12345!", role=User.Role.STOREKEEPER)
        self.product = Product.objects.create(sku="P001", name="Rice 25kg", category="Food")
        wh = Warehouse.objects.create(code="WH1", name="Main")
        self.dock = Location.objects.create(warehouse=wh, code="DOCK", kind=Location.Kind.RECEIVING)
        self.bin = Location.objects.create(warehouse=wh, code="A-01-01")
        self.stage = Location.objects.create(warehouse=wh, code="STAGE", kind=Location.Kind.STAGING)
        self.lot = Lot.objects.create(product=self.product, lot_number="L-1")

    def move(self, movement_type, qty, **kw):
        return record_movement(user=self.manager, movement_type=movement_type, product=self.product,
                               quantity=qty, lot=kw.pop("lot", self.lot), **kw)


class LedgerServiceTests(LedgerTestBase):
    def test_full_flow_updates_stock_per_location(self):
        self.move(T.RECEIVE, 100, to_location=self.dock)
        self.move(T.PUTAWAY, 100, from_location=self.dock, to_location=self.bin)
        self.move(T.PICK, 30, from_location=self.bin, to_location=self.stage)
        self.move(T.DISPATCH, 30, from_location=self.stage)
        self.assertEqual(stock_on_hand(self.product, location=self.dock), 0)
        self.assertEqual(stock_on_hand(self.product, location=self.bin), 70)
        self.assertEqual(stock_on_hand(self.product, location=self.stage), 0)
        self.assertEqual(stock_on_hand(self.product), 70)

    def test_cannot_take_more_than_available(self):
        self.move(T.RECEIVE, 10, to_location=self.dock)
        with self.assertRaises(ValidationError):
            self.move(T.PUTAWAY, 11, from_location=self.dock, to_location=self.bin)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_movement_without_lot_cannot_use_lot_stock(self):
        self.move(T.RECEIVE, 10, to_location=self.dock)
        with self.assertRaises(ValidationError):
            self.move(T.PUTAWAY, 5, lot=None, from_location=self.dock, to_location=self.bin)

    def test_location_rules(self):
        with self.assertRaises(ValidationError):
            self.move(T.RECEIVE, 5, from_location=self.dock)
        with self.assertRaises(ValidationError):
            self.move(T.DISPATCH, 5, from_location=self.stage, to_location=self.bin)

    def test_adjustment_needs_reason(self):
        with self.assertRaises(ValidationError):
            self.move(T.ADJUST, 5, to_location=self.bin)
        self.move(T.ADJUST, 5, to_location=self.bin, reason_code="COUNT")
        self.assertEqual(stock_on_hand(self.product, location=self.bin), 5)

    def test_ledger_is_append_only(self):
        m = self.move(T.RECEIVE, 10, to_location=self.dock)
        m.quantity = 20
        with self.assertRaises(ValidationError):
            m.save()
        with self.assertRaises(ValidationError):
            m.delete()


class LedgerApiTests(LedgerTestBase):
    def test_post_movement_and_read_stock(self):
        self.client.force_authenticate(self.keeper)
        url = reverse("stockmovement-list")
        r = self.client.post(url, {"movement_type": "RECEIVE", "product": self.product.pk,
                                   "lot": self.lot.pk, "to_location": self.dock.pk, "quantity": 40})
        self.assertEqual(r.status_code, 201, r.data)
        r = self.client.get(reverse("stock"), {"group_by": "product"})
        self.assertEqual(r.data, [{"product": self.product.pk, "product_sku": "P001",
                                   "product_name": "Rice 25kg", "quantity": 40}])

    def test_insufficient_stock_returns_400(self):
        self.client.force_authenticate(self.dispatcher)
        r = self.client.post(reverse("stockmovement-list"),
                             {"movement_type": "DISPATCH", "product": self.product.pk, "lot": self.lot.pk,
                              "from_location": self.stage.pk, "quantity": 1})
        self.assertEqual(r.status_code, 400)
        self.assertIn("quantity", r.data)

    def test_dispatcher_cannot_receive(self):
        self.client.force_authenticate(self.dispatcher)
        r = self.client.post(reverse("stockmovement-list"),
                             {"movement_type": "RECEIVE", "product": self.product.pk, "lot": self.lot.pk,
                              "to_location": self.dock.pk, "quantity": 1})
        self.assertEqual(r.status_code, 400)

    def test_movements_cannot_be_edited_via_api(self):
        self.client.force_authenticate(self.keeper)
        m = self.move(T.RECEIVE, 10, to_location=self.dock)
        r = self.client.delete(reverse("stockmovement-detail", args=[m.pk]))
        self.assertEqual(r.status_code, 405)

    def test_lot_trace(self):
        self.client.force_authenticate(self.manager)
        self.move(T.RECEIVE, 10, to_location=self.dock)
        self.move(T.PUTAWAY, 10, from_location=self.dock, to_location=self.bin)
        r = self.client.get(reverse("lot-trace", args=[self.lot.pk]))
        self.assertEqual([m["movement_type"] for m in r.data["movements"]], ["RECEIVE", "PUTAWAY"])
        self.assertEqual(r.data["current_stock"][0]["quantity"], 10)
        r = self.client.get(reverse("lot-by-number", args=["LOT:L-1"]))
        self.assertEqual(r.data["id"], self.lot.pk)

    def test_requires_login(self):
        r = self.client.get(reverse("stock"))
        self.assertEqual(r.status_code, 401)


class RolePermissionTests(LedgerTestBase):
    def post_movement(self, user, movement_type, **kw):
        self.client.force_authenticate(user)
        body = {"movement_type": movement_type, "product": self.product.pk, "lot": self.lot.pk, "quantity": 5, **kw}
        return self.client.post(reverse("stockmovement-list"), body)

    def test_manager_does_not_move_stock(self):
        r = self.post_movement(self.manager, "RECEIVE", to_location=self.dock.pk)
        self.assertEqual(r.status_code, 403)

    def test_dispatch_staff_cannot_see_stock(self):
        self.client.force_authenticate(self.dispatcher)
        self.assertEqual(self.client.get(reverse("stock")).status_code, 403)
        self.assertEqual(self.client.get(reverse("stockmovement-list")).status_code, 403)

    def test_storekeeper_cannot_dispatch_and_dispatcher_cannot_pick(self):
        self.move(T.RECEIVE, 10, to_location=self.stage)
        self.assertEqual(self.post_movement(self.keeper, "DISPATCH", from_location=self.stage.pk).status_code, 400)
        self.assertEqual(self.post_movement(self.dispatcher, "PICK", from_location=self.bin.pk,
                                            to_location=self.stage.pk).status_code, 400)
        self.assertEqual(self.post_movement(self.dispatcher, "DISPATCH", from_location=self.stage.pk).status_code, 201)

    def test_storekeeper_cannot_post_adjust_directly(self):
        r = self.post_movement(self.keeper, "ADJUST", to_location=self.bin.pk, reason_code="FOUND")
        self.assertEqual(r.status_code, 400)
        self.assertIn("adjustment request", str(r.data))

    def test_master_data_is_admin_only(self):
        from system.models import AuditLog

        admin = User.objects.create_user("adm", password="pass12345!", role=User.Role.ADMIN)
        url = reverse("product-list")
        body = {"sku": "P009", "name": "New", "category": "Food"}
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(url, body).status_code, 403)
        self.client.force_authenticate(admin)
        self.assertEqual(self.client.post(url, body).status_code, 201)
        self.assertTrue(AuditLog.objects.filter(action="CREATE", object_type="masterdata.Product").exists())


class AdjustmentTests(LedgerTestBase):
    def setUp(self):
        from system.models import SystemSettings

        super().setUp()
        s = SystemSettings.get()
        s.adjustment_approval_threshold = 10
        s.save()
        self.move(T.RECEIVE, 100, to_location=self.bin)
        self.client.force_authenticate(self.keeper)

    def request_adjustment(self, qty, direction="DECREASE", reason="DAMAGED"):
        return self.client.post(reverse("adjustmentrequest-list"), {
            "product": self.product.pk, "lot": self.lot.pk, "location": self.bin.pk,
            "direction": direction, "quantity": qty, "reason_code": reason})

    def test_small_adjustment_is_applied_at_once(self):
        r = self.request_adjustment(5)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "APPLIED")
        self.assertTrue(r.data["auto_approved"])
        self.assertEqual(stock_on_hand(self.product, location=self.bin), 95)

    def test_large_adjustment_needs_manager_approval(self):
        r = self.request_adjustment(40)
        self.assertEqual(r.data["status"], "PENDING")
        self.assertEqual(stock_on_hand(self.product, location=self.bin), 100)
        url = reverse("adjustmentrequest-approve", args=[r.data["id"]])
        self.assertEqual(self.client.post(url).status_code, 403)  # storekeeper cannot approve
        self.client.force_authenticate(self.manager)
        r = self.client.post(url, {"note": "Checked"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["status"], "APPLIED")
        self.assertEqual(stock_on_hand(self.product, location=self.bin), 60)

    def test_rejected_adjustment_changes_nothing(self):
        r = self.request_adjustment(40, direction="INCREASE", reason="FOUND")
        self.client.force_authenticate(self.manager)
        r = self.client.post(reverse("adjustmentrequest-reject", args=[r.data["id"]]))
        self.assertEqual(r.data["status"], "REJECTED")
        self.assertEqual(stock_on_hand(self.product, location=self.bin), 100)

    def test_reason_code_required(self):
        self.assertEqual(self.request_adjustment(5, reason="WHATEVER").status_code, 400)

    def test_storekeeper_sees_only_own_requests(self):
        self.request_adjustment(40)
        other = User.objects.create_user("keeper2", password="pass12345!", role=User.Role.STOREKEEPER)
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(reverse("adjustmentrequest-list")).data["count"], 0)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(reverse("adjustmentrequest-list")).data["count"], 1)


class MovementSerializerTests(LedgerTestBase):
    def test_missing_side_is_null_not_python_text(self):
        self.move(T.RECEIVE, 10, to_location=self.dock)
        self.move(T.ADJUST, 2, from_location=self.dock, reason_code="DAMAGED")
        self.client.force_authenticate(self.manager)
        rows = {m["movement_type"]: m for m in self.client.get(reverse("stockmovement-list")).data["results"]}
        self.assertIsNone(rows["RECEIVE"]["from_location_code"])
        self.assertEqual(rows["RECEIVE"]["to_location_code"], "WH1/DOCK")
        self.assertEqual(rows["ADJUST"]["from_location_code"], "WH1/DOCK")
        self.assertIsNone(rows["ADJUST"]["to_location_code"])
