"""AI replenishment: proposals from the assessment → Manager review → Procurement creates POs."""
from datetime import date

from django.urls import reverse

from ai_engine.models import ModelVersion, ReorderPolicy, RiskPrediction
from inbound.models import PurchaseOrder
from outbound.tests import WorkflowBase

from .models import Recommendation


class ReplenishmentTests(WorkflowBase):
    def setUp(self):
        super().setUp()
        mv = ModelVersion.objects.create(kind="RISK", name="test", file_path="x")
        self.put_lot("L1", 30, self.bin_a)  # 30 on hand
        ReorderPolicy.objects.create(
            product=self.product, calculated_on=date.today(), method="DYNAMIC", avg_daily_demand=10, demand_std=2,
            avg_lead_time_days=5, lead_time_std=1, service_level_z=1.65, safety_stock=20, reorder_point=70,
            order_quantity=120)
        RiskPrediction.objects.create(product=self.product, date=date.today(), risk_class="High",
                                      probabilities={"High": 0.9, "Medium": 0.08, "Low": 0.02}, model_version=mv)

    def generate(self):
        r = self.as_(self.manager).post(reverse("recommendation-generate"))
        self.assertEqual(r.status_code, 200, r.data)
        return r.data["created"]

    def test_proposal_quantity_and_reason(self):
        self.assertEqual(self.generate(), 1)
        rec = Recommendation.objects.get()
        # Q = max(EOQ 120, ROP 70 - position 30 + d*L 50 = 90, MOQ 10) = 120
        self.assertEqual(rec.suggested_quantity, 120)
        self.assertEqual(rec.inventory_position, 30)
        self.assertIn("reorder point", rec.reason)
        self.assertIn("High stockout risk", rec.reason)
        self.assertEqual(self.generate(), 0)  # no duplicate while one is open

    def test_manager_approves_procurement_orders(self):
        self.generate()
        rec = Recommendation.objects.get()
        self.assertEqual(self.as_(self.procurement).post(reverse("recommendation-approve", args=[rec.pk])).status_code, 403)
        r = self.as_(self.manager).post(reverse("recommendation-approve", args=[rec.pk]), {"quantity": 150})
        self.assertEqual((r.data["status"], r.data["quantity"]), ("APPROVED", 150))

        url = reverse("recommendation-create-orders")
        self.assertEqual(self.as_(self.manager).post(url, {"ids": [rec.pk]}, format="json").status_code, 403)
        r = self.as_(self.procurement).post(url, {"ids": [rec.pk]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        po = PurchaseOrder.objects.get()
        self.assertEqual((po.status, po.supplier, po.lines.get().quantity_ordered), ("DRAFT", self.supplier, 150))
        rec.refresh_from_db()
        self.assertEqual((rec.status, rec.purchase_order), ("ORDERED", po))
        # The new PO now counts as on order, so the next run does not propose it again
        self.as_(self.procurement).post(reverse("purchaseorder-approve", args=[po.pk]))
        self.assertEqual(self.generate(), 0)

    def test_rejected_and_unapproved_cannot_be_ordered(self):
        self.generate()
        rec = Recommendation.objects.get()
        r = self.as_(self.procurement).post(reverse("recommendation-create-orders"), {"ids": [rec.pk]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.as_(self.manager).post(reverse("recommendation-reject", args=[rec.pk]), {"note": "Promotion ending"})
        rec.refresh_from_db()
        self.assertEqual(rec.status, "REJECTED")

    def test_who_can_see_recommendations(self):
        self.generate()
        for user, code in ((self.manager, 200), (self.procurement, 200), (self.keeper, 403), (self.dispatcher, 403)):
            self.assertEqual(self.as_(user).get(reverse("recommendation-list")).status_code, code)
