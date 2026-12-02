"""Supplier portal: PO sent to supplier → response → delivery notice → arrival → performance and AI data."""
from datetime import timedelta

from django.core import mail
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from inbound.models import PurchaseOrder, ShipmentNotice
from masterdata.models import Supplier, SupplierProduct
from outbound.tests import WorkflowBase


class SupplierPortalTests(WorkflowBase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.supplier.email = "orders@dairy.example"
        self.supplier.save()
        self.portal = User.objects.create_user("dairy", password="pass12345!", role=User.Role.SUPPLIER,
                                               supplier=self.supplier, email="ana@dairy.example")
        self.procurement.email = "buyer@lmas.example"
        self.procurement.save()
        # another supplier with its own portal account
        self.other = Supplier.objects.create(code="SUP-2", name="Other Co")
        SupplierProduct.objects.create(supplier=self.other, product=self.product, unit_price=3, promised_lead_time_days=4)
        self.other_user = User.objects.create_user("other", password="pass12345!", role=User.Role.SUPPLIER,
                                                   supplier=self.other)

    def approved_po(self, supplier=None, qty=100):
        r = self.as_(self.procurement).post(reverse("purchaseorder-list"), {
            "supplier": (supplier or self.supplier).pk,
            "lines": [{"product": self.product.pk, "quantity_ordered": qty}]}, format="json")
        self.as_(self.procurement).post(reverse("purchaseorder-approve", args=[r.data["id"]]))
        return PurchaseOrder.objects.get(pk=r.data["id"])

    def respond(self, po, user=None, **body):
        return self.as_(user or self.portal).post(reverse("portal-po-respond", args=[po.pk]), body, format="json")

    def test_approval_sends_po_to_supplier_portal_and_email(self):
        mail.outbox.clear()
        po = self.approved_po()
        self.assertEqual(po.supplier_status, "PENDING")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(po.number, mail.outbox[0].subject)
        self.assertEqual(sorted(mail.outbox[0].to), ["ana@dairy.example", "orders@dairy.example"])
        r = self.as_(self.portal).get(reverse("portal-po-list"))
        self.assertEqual([o["number"] for o in r.data["results"]], [po.number])

    def test_supplier_sees_only_its_own_orders_and_nothing_internal(self):
        mine, theirs = self.approved_po(), self.approved_po(self.other)
        self.assertEqual(self.as_(self.portal).get(reverse("portal-po-detail", args=[theirs.pk])).status_code, 404)
        self.assertEqual(self.respond(theirs, accept=True).status_code, 404)
        self.assertEqual(self.as_(self.other_user).get(reverse("portal-po-list")).data["count"], 1)
        for name in ("product-list", "supplier-list", "stock", "purchaseorder-list", "salesorder-list",
                     "ai-overview", "alert-list", "user-list", "system-settings", "recommendation-list"):
            self.assertEqual(self.as_(self.portal).get(reverse(name)).status_code, 403, name)
        # and staff cannot use the portal endpoints
        self.assertEqual(self.as_(self.procurement).get(reverse("portal-po-list")).status_code, 403)
        self.assertEqual(mine.supplier, self.supplier)

    def test_reject_needs_reason_and_notifies_procurement(self):
        po = self.approved_po()
        self.assertEqual(self.respond(po, accept=False).status_code, 400)
        mail.outbox.clear()
        r = self.respond(po, accept=False, note="Product discontinued")
        self.assertEqual(r.data["supplier_status"], "REJECTED")
        self.assertEqual(mail.outbox[0].to, ["buyer@lmas.example"])
        self.assertIn("REJECTED", mail.outbox[0].subject)
        self.assertEqual(self.respond(po, accept=True).status_code, 400)  # already answered

    def test_accept_with_quantity_and_date_change(self):
        po = self.approved_po(qty=100)
        line = po.lines.get()
        new_date = po.expected_date + timedelta(days=3)
        r = self.respond(po, accept=True, quantities={str(line.pk): 80}, proposed_delivery_date=str(new_date),
                         note="80 now, rest next month")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["supplier_status"], r.data["lines"][0]["quantity_confirmed"]), ("ACCEPTED", 80))
        self.assertEqual(r.data["proposed_delivery_date"], str(new_date))
        self.assertEqual(self.respond(PurchaseOrder.objects.get(pk=po.pk), accept=True, quantities={str(line.pk): 150}).status_code, 400)
        # Procurement accepts the new date: it becomes the expected date
        r = self.as_(self.procurement).post(reverse("purchaseorder-accept-proposed-date", args=[po.pk]))
        self.assertEqual((r.data["expected_date"], r.data["proposed_delivery_date"]), (str(new_date), None))

    def test_delivery_notice_and_arrival(self):
        po = self.approved_po(qty=100)
        line = po.lines.get()
        url = reverse("portal-po-notices", args=[po.pk])
        body = {"dispatch_date": str(self.today), "expected_arrival_date": str(self.today + timedelta(days=2)),
                "quantities": {str(line.pk): 60}, "tracking_reference": "TRK-1"}
        self.assertEqual(self.as_(self.portal).post(url, body, format="json").status_code, 400)  # not accepted yet
        self.respond(po, accept=True)
        r = self.as_(self.portal).post(url, body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        notice_id = r.data["id"]
        too_much = {**body, "quantities": {str(line.pk): 50}}  # only 40 left to announce
        self.assertEqual(self.as_(self.portal).post(url, too_much, format="json").status_code, 400)

        upd = reverse("portal-notice-update-notice", args=[notice_id])
        self.assertEqual(self.as_(self.portal).post(upd, {"status": "IN_TRANSIT"}).data["status"], "IN_TRANSIT")
        self.assertEqual(self.as_(self.portal).post(upd, {"status": "PREPARING"}).status_code, 400)  # no going back
        self.assertEqual(self.as_(self.other_user).post(upd, {"status": "DELIVERED"}).status_code, 404)

        # Warehouse records the arrival against the notice; the announced quantity is kept
        r = self.as_(self.keeper).post(reverse("purchaseorder-arrive", args=[po.pk]), {"shipment_notice": notice_id})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["lines"][0]["quantity_notified"], r.data["delivery_note"]), (60, "TRK-1"))
        self.assertEqual(ShipmentNotice.objects.get(pk=notice_id).status, "RECEIVED")
        self.as_(self.keeper).post(reverse("goodsreceipt-inspect", args=[r.data["id"]]),
                                   {"lines": [{"line": r.data["lines"][0]["id"], "quantity_received": 58}]}, format="json")
        # The supplier sees what the warehouse found, and its record
        order = self.as_(self.portal).get(reverse("portal-po-detail", args=[po.pk])).data
        self.assertEqual(order["receipts"][0]["summary"]["accepted"], 58)
        perf = self.as_(self.portal).get(reverse("portal-performance")).data
        self.assertEqual((perf["orders_sent"], perf["accepted"], perf["deliveries"]), (1, 1, 1))

    def test_lead_time_history_for_retraining(self):
        po = self.approved_po(qty=10)
        self.respond(po, accept=True)
        PurchaseOrder.objects.filter(pk=po.pk).update(order_date=self.today - timedelta(days=6))
        r = self.as_(self.keeper).post(reverse("purchaseorder-arrive", args=[po.pk]))
        self.as_(self.keeper).post(reverse("goodsreceipt-inspect", args=[r.data["id"]]),
                                   {"lines": [{"line": r.data["lines"][0]["id"], "quantity_received": 10}]}, format="json")
        r = self.as_(self.procurement).get(reverse("lead-time-history"))
        row = r.data["rows"][0]
        self.assertEqual((row["supplier_id"], row["product_id"], row["actual_supplier_lead_time_days"],
                          row["expected_supplier_lead_time_days"]), ("SUP-1", "SKU-1", 6, 5))
        csv = self.as_(self.procurement).get(reverse("lead-time-history"), {"download": "csv"})
        self.assertTrue(csv.content.decode().startswith("supplier_id,expected_supplier_lead_time_days,product_id"))
        self.assertEqual(self.as_(self.keeper).get(reverse("lead-time-history")).status_code, 403)

    def test_supplier_account_needs_a_supplier(self):
        admin = User.objects.create_user("adm", password="pass12345!", role=User.Role.ADMIN)
        r = self.as_(admin).post(reverse("user-list"), {"username": "x", "password": "pass12345!x", "role": "SUPPLIER"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("supplier", r.data)
