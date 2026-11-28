"""End-to-end workflow tests: purchase order → receipt → put-away → sales order → FEFO pick → ship → deliver."""
from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from inbound.models import PurchaseOrder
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


class InboundTests(WorkflowBase):
    def create_po(self, qty=100):
        r = self.as_(self.manager).post(reverse("purchaseorder-list"), {
            "supplier": self.supplier.pk, "lines": [{"product": self.product.pk, "quantity_ordered": qty}]},
            format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data

    def test_po_approve_and_partial_receipts(self):
        po = self.create_po(100)
        self.assertEqual(po["lines"][0]["unit_price"], "2.00")  # price taken from the supplier offer
        r = self.as_(self.manager).post(reverse("purchaseorder-approve", args=[po["id"]]))
        self.assertEqual(r.data["status"], "APPROVED")
        self.assertEqual(r.data["expected_date"], str(timezone.localdate() + timedelta(days=5)))

        line = po["lines"][0]["id"]
        url = reverse("purchaseorder-receive", args=[po["id"]])
        self.assertEqual(self.as_(self.manager).post(url, {"lines": []}, format="json").status_code, 403)
        r = self.as_(self.keeper).post(url, {"lines": [{"po_line": line, "quantity": 60,
                                                         "expiry_date": "2027-01-31"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        lot_number = r.data["lines"][0]["lot_number"]
        self.assertTrue(lot_number.startswith("L-"))
        self.assertEqual(PurchaseOrder.objects.get().status, "PARTIAL")
        self.assertEqual(stock_on_hand(self.product, location=self.dock), 60)

        r = self.as_(self.keeper).post(url, {"lines": [{"po_line": line, "quantity": 50}]}, format="json")
        self.assertEqual(r.status_code, 400)  # only 40 outstanding
        self.as_(self.keeper).post(url, {"lines": [{"po_line": line, "quantity": 40}]}, format="json")
        self.assertEqual(PurchaseOrder.objects.get().status, "RECEIVED")

    def test_minimum_order_quantity_and_supplier_check(self):
        r = self.as_(self.manager).post(reverse("purchaseorder-list"), {
            "supplier": self.supplier.pk, "lines": [{"product": self.product.pk, "quantity_ordered": 5}]},
            format="json")
        self.assertEqual(r.status_code, 400)
        other = Supplier.objects.create(code="SUP-2", name="Other")
        r = self.as_(self.manager).post(reverse("purchaseorder-list"), {
            "supplier": other.pk, "lines": [{"product": self.product.pk, "quantity_ordered": 50}]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_storekeeper_cannot_create_po_and_does_not_see_drafts(self):
        self.create_po()
        r = self.as_(self.keeper).post(reverse("purchaseorder-list"), {
            "supplier": self.supplier.pk, "lines": [{"product": self.product.pk, "quantity_ordered": 50}]},
            format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.as_(self.keeper).get(reverse("purchaseorder-list")).data["count"], 0)

    def test_on_order_counts_in_inventory_position(self):
        po = self.create_po(100)
        self.as_(self.manager).post(reverse("purchaseorder-approve", args=[po["id"]]))
        row = next(r for r in self.as_(self.manager).get(reverse("ai-overview")).data if r["sku"] == "SKU-1")
        self.assertEqual(row["on_order"], 100)
        self.assertEqual(row["inventory_position"], 100)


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

        # Dispatcher ships, dispatches, confirms delivery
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
        self.as_(self.dispatcher).post(reverse("shipment-list"), {"sales_order": so["id"]})
        r = self.as_(self.dispatcher).get(reverse("shipment-list"), {"late": "true"})
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(Shipment.objects.get().days_late, 2)
