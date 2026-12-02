"""Inbound workflow: order → arrival → inspection → stock, with the ordered-vs-received comparison."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from inventory.services import stock_on_hand
from outbound.tests import WorkflowBase

from .models import GoodsReceipt, PurchaseOrder


class InboundWorkflowTests(WorkflowBase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def create_po(self, qty=500, expected=None):
        body = {"supplier": self.supplier.pk, "lines": [{"product": self.product.pk, "quantity_ordered": qty}]}
        if expected:
            body["expected_date"] = str(expected)
        r = self.as_(self.procurement).post(reverse("purchaseorder-list"), body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data

    def approve(self, po):
        r = self.as_(self.procurement).post(reverse("purchaseorder-approve", args=[po["id"]]))
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def backdate(self, po, ordered_days_ago, expected_days_ago):
        """Pretend the PO was approved earlier so the delivery can be late."""
        PurchaseOrder.objects.filter(pk=po["id"]).update(
            order_date=self.today - timedelta(days=ordered_days_ago),
            expected_date=self.today - timedelta(days=expected_days_ago))

    def arrive(self, po, **body):
        return self.as_(self.keeper).post(reverse("purchaseorder-arrive", args=[po["id"]]), body, format="json")

    def inspect(self, receipt, lines, user=None):
        return self.as_(user or self.keeper).post(reverse("goodsreceipt-inspect", args=[receipt["id"]]),
                                                  {"lines": lines}, format="json")

    def test_expected_date_from_lead_time_or_manager(self):
        po = self.approve(self.create_po())
        self.assertEqual(po["expected_date"], str(self.today + timedelta(days=5)))  # promised 5 days
        po2 = self.approve(self.create_po(expected=self.today + timedelta(days=9)))
        self.assertEqual(po2["expected_date"], str(self.today + timedelta(days=9)))

    def test_laptop_example_late_and_short(self):
        """500 ordered, expected 2 days ago, 480 arrive today: 2 days late, 20 missing, lead time over promise."""
        po = self.approve(self.create_po(500))
        self.backdate(po, ordered_days_ago=7, expected_days_ago=2)

        # Step 1: arrival. Nothing in stock yet.
        r = self.arrive(po, delivery_note="DN-778")
        self.assertEqual(r.status_code, 201, r.data)
        receipt = r.data
        self.assertEqual(receipt["status"], "ARRIVED")
        self.assertEqual(receipt["lines"][0]["quantity_expected"], 500)
        self.assertEqual(stock_on_hand(self.product), 0)
        self.assertEqual(self.arrive(po).status_code, 400)  # one open delivery at a time

        # Step 2: inspection
        r = self.inspect(receipt, [{"line": receipt["lines"][0]["id"], "quantity_received": 480,
                                    "expiry_date": "2027-12-31"}])
        self.assertEqual(r.status_code, 200, r.data)
        s = r.data["summary"]
        self.assertEqual((s["expected"], s["received"], s["missing"], s["rejected"], s["accepted"]), (500, 480, 20, 0, 480))
        self.assertEqual(s["delay_days"], 2)
        self.assertEqual(s["lead_time_days"], 7)
        self.assertEqual(s["promised_lead_time_days"], 5)
        self.assertEqual(s["lead_time_vs_promised"], 2)
        self.assertEqual(stock_on_hand(self.product, location=self.dock), 480)

        # The 20 missing laptops stay outstanding until the Manager closes the PO short
        po = self.as_(self.procurement).get(reverse("purchaseorder-detail", args=[po["id"]])).data
        self.assertEqual(po["status"], "PARTIAL")
        self.assertEqual(po["lines"][0]["quantity_outstanding"], 20)
        r = self.as_(self.procurement).post(reverse("purchaseorder-close-short", args=[po["id"]]),
                                        {"reason": "Supplier out of stock"})
        self.assertEqual(r.data["status"], "CLOSED")
        self.assertEqual(r.data["lines"][0]["quantity_outstanding"], 0)

        perf = self.as_(self.manager).get(reverse("supplier-performance")).data[0]
        self.assertEqual((perf["deliveries"], perf["on_time_rate"], perf["avg_delay_days"], perf["fill_rate"]),
                         (1, 0.0, 2.0, 0.96))

    def test_rejected_units_not_stocked_and_stay_outstanding(self):
        po = self.approve(self.create_po(100))
        receipt = self.arrive(po).data
        line = receipt["lines"][0]["id"]
        r = self.inspect(receipt, [{"line": line, "quantity_received": 100, "quantity_rejected": 8}])
        self.assertEqual(r.status_code, 400)  # reason required
        r = self.inspect(receipt, [{"line": line, "quantity_received": 100, "quantity_rejected": 8,
                                    "reject_reason": "DAMAGED"}])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["summary"]["accepted"], 92)
        self.assertEqual(r.data["summary"]["delay_days"], -5)  # arrived 5 days early
        self.assertEqual(stock_on_hand(self.product), 92)
        # Replacement delivery for the 8 rejected units completes the PO
        receipt2 = self.arrive(po).data
        self.assertEqual(receipt2["lines"][0]["quantity_expected"], 8)
        self.inspect(receipt2, [{"line": receipt2["lines"][0]["id"], "quantity_received": 8}])
        self.assertEqual(PurchaseOrder.objects.get(pk=po["id"]).status, "RECEIVED")

    def test_over_delivery_must_be_rejected(self):
        po = self.approve(self.create_po(50))
        receipt = self.arrive(po).data
        r = self.inspect(receipt, [{"line": receipt["lines"][0]["id"], "quantity_received": 55}])
        self.assertEqual(r.status_code, 400)
        self.assertIn("over-delivery", r.data["detail"])
        r = self.inspect(receipt, [{"line": receipt["lines"][0]["id"], "quantity_received": 55,
                                    "quantity_rejected": 5, "reject_reason": "OTHER"}])
        self.assertEqual(r.status_code, 200)

    def test_roles_and_dates(self):
        po = self.approve(self.create_po(50))
        self.assertEqual(self.as_(self.manager).post(reverse("purchaseorder-arrive", args=[po["id"]])).status_code, 403)
        self.assertEqual(self.arrive(po, arrival_date=str(self.today + timedelta(days=1))).status_code, 400)
        receipt = self.arrive(po).data
        r = self.inspect(receipt, [{"line": receipt["lines"][0]["id"], "quantity_received": 50}], user=self.manager)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.as_(self.keeper).get(reverse("supplier-performance")).status_code, 403)
        # Cannot close short while a delivery waits for inspection
        r = self.as_(self.procurement).post(reverse("purchaseorder-close-short", args=[po["id"]]))
        self.assertEqual(r.status_code, 400)

    def test_on_order_counts_only_accepted_units(self):
        po = self.approve(self.create_po(100))
        row = lambda: next(r for r in self.as_(self.manager).get(reverse("ai-overview")).data if r["sku"] == "SKU-1")
        self.assertEqual(row()["on_order"], 100)
        receipt = self.arrive(po).data
        self.assertEqual(row()["on_order"], 100)  # arrived but not inspected: still on order, not in stock
        self.inspect(receipt, [{"line": receipt["lines"][0]["id"], "quantity_received": 60}])
        self.assertEqual((row()["on_order"], row()["stock_on_hand"]), (40, 60))


class ProcurementRoleTests(WorkflowBase):
    def test_manager_follows_but_does_not_create_purchase_orders(self):
        body = {"supplier": self.supplier.pk, "lines": [{"product": self.product.pk, "quantity_ordered": 20}]}
        self.assertEqual(self.as_(self.manager).post(reverse("purchaseorder-list"), body, format="json").status_code, 403)
        self.assertEqual(self.as_(self.procurement).post(reverse("purchaseorder-list"), body, format="json").status_code, 201)
        self.assertEqual(self.as_(self.manager).get(reverse("purchaseorder-list")).data["count"], 1)
        self.assertEqual(self.as_(self.dispatcher).get(reverse("purchaseorder-list")).status_code, 403)

    def test_procurement_manages_suppliers_but_not_products(self):
        r = self.as_(self.procurement).post(reverse("supplier-list"), {"code": "SUP-9", "name": "New supplier"})
        self.assertEqual(r.status_code, 201)
        r = self.as_(self.procurement).post(reverse("product-list"), {"sku": "X-1", "name": "X", "category": "Food"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.as_(self.manager).post(reverse("supplier-list"), {"code": "SUP-8", "name": "N"}).status_code, 403)

    def test_warehouse_staff_manage_locations(self):
        body = {"warehouse": self.wh.pk, "code": "C-01", "kind": "STORAGE"}
        self.assertEqual(self.as_(self.keeper).post(reverse("location-list"), body).status_code, 201)
        self.assertEqual(self.as_(self.dispatcher).post(reverse("location-list"), {**body, "code": "C-02"}).status_code, 403)
