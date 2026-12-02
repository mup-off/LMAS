"""End-to-end workflow tests: purchase order → receipt → put-away → sales order → FEFO pick → ship → deliver."""
from datetime import date, timedelta

from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User
from inventory.models import Lot, StockMovement
from inventory.services import record_movement, stock_on_hand
from masterdata.models import Customer, Location, Product, Supplier, SupplierProduct, Warehouse

from .models import PickList, SalesOrder, Shipment

T = StockMovement.Type


class WorkflowBase(APITestCase):
    def setUp(self):
        mk = User.objects.create_user
        self.manager = mk("man", password="pass12345!", role=User.Role.MANAGER)
        self.keeper = mk("kee", password="pass12345!", role=User.Role.STOREKEEPER)
        self.dispatcher = mk("dis", password="pass12345!", role=User.Role.DISPATCHER)
        self.procurement = mk("pro", password="pass12345!", role=User.Role.PROCUREMENT)
        self.wh = Warehouse.objects.create(code="WH1", name="Main")
        self.dock = Location.objects.create(warehouse=self.wh, code="DOCK", kind=Location.Kind.RECEIVING)
        self.stage = Location.objects.create(warehouse=self.wh, code="STAGE", kind=Location.Kind.STAGING)
        self.bin_a = Location.objects.create(warehouse=self.wh, code="A-01")
        self.bin_b = Location.objects.create(warehouse=self.wh, code="B-01")
        self.product = Product.objects.create(sku="SKU-1", name="Milk", category="Food")
        self.supplier = Supplier.objects.create(code="SUP-1", name="Dairy Co")
        SupplierProduct.objects.create(supplier=self.supplier, product=self.product, unit_price=2,
                                       min_order_qty=10, promised_lead_time_days=5)
        self.customer = Customer.objects.create(code="CUS-1", name="Shop")

    def as_(self, user):
        self.client.force_authenticate(user)
        return self.client

    def put_lot(self, number, qty, bin_, expiry=None):
        lot = Lot.objects.create(product=self.product, lot_number=number, expiry_date=expiry)
        record_movement(user=self.keeper, movement_type=T.RECEIVE, product=self.product, lot=lot, quantity=qty,
                        to_location=bin_.warehouse.locations.get(code="DOCK"))
        record_movement(user=self.keeper, movement_type=T.PUTAWAY, product=self.product, lot=lot, quantity=qty,
                        from_location=self.dock, to_location=bin_)
        return lot


class OutboundTests(WorkflowBase):
    def create_so(self, qty, priority="NORMAL", promised=None):
        r = self.as_(self.manager).post(reverse("salesorder-list"), {
            "customer": self.customer.pk, "priority": priority,
            "promised_date": str(promised or date.today() + timedelta(days=3)),
            "lines": [{"product": self.product.pk, "quantity": qty}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data

    def test_fefo_allocation_uses_earliest_expiry_first(self):
        late = self.put_lot("LATE", 50, self.bin_a, expiry=date(2027, 6, 1))
        early = self.put_lot("EARLY", 30, self.bin_b, expiry=date(2027, 1, 1))
        so = self.create_so(40)
        r = self.as_(self.manager).post(reverse("salesorder-allocate", args=[so["id"]]))
        self.assertEqual(r.status_code, 200, r.data)
        pl = PickList.objects.get()
        self.assertEqual(pl.method, "FEFO")
        taken = {line.lot_id: line.quantity for line in pl.lines.all()}
        self.assertEqual(taken, {early.pk: 30, late.pk: 10})

    def test_allocation_respects_reservations_and_reports_shortage(self):
        self.put_lot("L1", 50, self.bin_a)
        so1 = self.create_so(40)
        self.as_(self.manager).post(reverse("salesorder-allocate", args=[so1["id"]]))
        so2 = self.create_so(20)
        r = self.as_(self.manager).post(reverse("salesorder-allocate", args=[so2["id"]]))
        self.assertEqual(r.status_code, 400)
        self.assertIn("10 of 20 available", r.data["detail"])
        # Cancelling the first order releases its reservation
        self.as_(self.manager).post(reverse("salesorder-cancel", args=[so1["id"]]))
        r = self.as_(self.manager).post(reverse("salesorder-allocate", args=[so2["id"]]))
        self.assertEqual(r.status_code, 200)

    def test_full_outbound_flow(self):
        lot = self.put_lot("L1", 50, self.bin_a, expiry=date(2027, 1, 1))
        so = self.create_so(20, priority="HIGH", promised=date.today() - timedelta(days=1))
        self.as_(self.manager).post(reverse("salesorder-allocate", args=[so["id"]]))
        pl = PickList.objects.get()
        line = pl.lines.get()
        url = reverse("picklist-pick", args=[pl.pk])

        # Only storekeepers pick, and the scanned lot must match
        self.assertEqual(self.as_(self.dispatcher).post(url, {"line": line.pk, "scanned_code": "LOT:L1"}).status_code, 403)
        r = self.as_(self.keeper).post(url, {"line": line.pk, "scanned_code": "LOT:WRONG"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Wrong lot", r.data["detail"])
        r = self.as_(self.keeper).post(url, {"line": line.pk, "scanned_code": "LOT:L1"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["status"], "COMPLETED")
        self.assertEqual(SalesOrder.objects.get().status, "PICKED")
        self.assertEqual(stock_on_hand(self.product, location=self.stage), 20)

        # Warehouse Staff pack it; only packed orders can be shipped
        r = self.as_(self.dispatcher).post(reverse("shipment-list"), {"sales_order": so["id"]})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.as_(self.dispatcher).post(reverse("salesorder-pack", args=[so["id"]]),
                                                        {"packages": 2}).status_code, 403)
        r = self.as_(self.keeper).post(reverse("salesorder-pack", args=[so["id"]]),
                                       {"packages": 2, "package_weight_kg": "18.5"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["status"], r.data["packages"]), ("PACKED", 2))

        # Dispatch Staff ship, dispatch, confirm delivery
        self.assertEqual(self.as_(self.manager).post(reverse("shipment-list"), {"sales_order": so["id"]}).status_code, 403)
        r = self.as_(self.dispatcher).post(reverse("shipment-list"), {"sales_order": so["id"], "carrier": "Own truck"})
        self.assertEqual(r.status_code, 201, r.data)
        sh = r.data["id"]
        self.assertTrue(r.data["is_late"])  # promised yesterday
        self.assertEqual(r.data["lots"], [{"product_sku": "SKU-1", "lot_number": "L1",
                                           "expiry_date": date(2027, 1, 1), "quantity": 20}])
        r = self.as_(self.dispatcher).post(reverse("shipment-dispatch-shipment", args=[sh]))
        self.assertEqual(r.data["status"], "DISPATCHED")
        self.assertEqual(stock_on_hand(self.product), 30)
        r = self.as_(self.dispatcher).post(reverse("shipment-confirm-delivery", args=[sh]),
                                           {"delivered_date": str(date.today()), "received_by_name": "J. Doe"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["days_late"], 1)
        self.assertEqual(SalesOrder.objects.get().status, "DELIVERED")

        # The lot trace now shows the customer
        trace = self.as_(self.dispatcher).get(reverse("lot-trace", args=[lot.pk])).data
        self.assertEqual(trace["destinations"][0]["customer"], "Shop")
        self.assertEqual([m["movement_type"] for m in trace["movements"]],
                         ["RECEIVE", "PUTAWAY", "PICK", "DISPATCH"])

    def test_late_filter_and_priority(self):
        self.put_lot("L1", 50, self.bin_a)
        so = self.create_so(10, promised=date.today() - timedelta(days=2))
        r = self.as_(self.manager).post(reverse("salesorder-set-priority", args=[so["id"]]), {"priority": "HIGH"})
        self.assertEqual(r.data["priority"], "HIGH")
        self.as_(self.manager).post(reverse("salesorder-allocate", args=[so["id"]]))
        pl = PickList.objects.get()
        self.as_(self.keeper).post(reverse("picklist-pick", args=[pl.pk]),
                                   {"line": pl.lines.get().pk, "scanned_code": "L1"})
        self.as_(self.keeper).post(reverse("salesorder-pack", args=[so["id"]]), {"packages": 1})
        self.as_(self.dispatcher).post(reverse("shipment-list"), {"sales_order": so["id"]})
        r = self.as_(self.dispatcher).get(reverse("shipment-list"), {"late": "true"})
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(Shipment.objects.get().days_late, 2)


class ConditionTests(WorkflowBase):
    def test_damaged_or_expired_lots_are_not_allocated(self):
        from datetime import date, timedelta
        good = self.put_lot("GOOD", 20, self.bin_a, expiry=date(2027, 6, 1))
        damaged = self.put_lot("DMG", 50, self.bin_b, expiry=date(2027, 1, 1))
        self.put_lot("OLD", 50, self.bin_b, expiry=date.today() - timedelta(days=1))
        r = self.as_(self.manager).post(reverse("lot-set-condition", args=[damaged.pk]), {"condition": "DAMAGED"})
        self.assertEqual(r.status_code, 403)  # only Warehouse Staff
        r = self.as_(self.keeper).post(reverse("lot-set-condition", args=[damaged.pk]),
                                       {"condition": "DAMAGED", "note": "Water damage"})
        self.assertEqual(r.data["condition"], "DAMAGED")
        so = self.as_(self.manager).post(reverse("salesorder-list"), {
            "customer": self.customer.pk, "promised_date": str(date.today()),
            "lines": [{"product": self.product.pk, "quantity": 30}]}, format="json").data
        r = self.as_(self.manager).post(reverse("salesorder-allocate", args=[so["id"]]))
        self.assertEqual(r.status_code, 400)  # only the 20 good units can be used
        self.assertIn("20 of 30", r.data["detail"])
        self.assertEqual(good.condition, "GOOD")
