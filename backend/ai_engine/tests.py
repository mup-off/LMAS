import unittest
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User
from masterdata.models import Product, Supplier, SupplierProduct

from . import registry
from .models import DemandHistory, RiskPrediction
from .pipeline import calculate_policy

MODELS_PRESENT = all(
    (Path(settings.AI_MODELS_DIR) / s.folder / s.model_file).exists() for s in registry.SPECS.values()
)


class PolicyFormulaTests(unittest.TestCase):
    def test_safety_stock_and_reorder_point(self):
        p = calculate_policy(predicted_7d=70, p10_7d=70, p90_7d=70, lead_time=5, p90_lead_time=5,
                             abc_class="B", ordering_cost=50, holding_cost=10, min_order_qty=1)
        # No uncertainty: safety stock 0, ROP = daily demand x lead time
        self.assertAlmostEqual(p.avg_daily_demand, 10)
        self.assertAlmostEqual(p.safety_stock, 0)
        self.assertAlmostEqual(p.reorder_point, 50)
        # EOQ = sqrt(2 x 3650 x 50 / 10) = 191.05 -> 192
        self.assertEqual(p.order_quantity, 192)

    def test_min_order_quantity_and_uncertainty(self):
        p = calculate_policy(predicted_7d=70, p10_7d=50, p90_7d=90, lead_time=5, p90_lead_time=8,
                             abc_class="A", ordering_cost=50, holding_cost=10, min_order_qty=500)
        self.assertGreater(p.safety_stock, 0)
        self.assertEqual(p.service_level_z, 2.05)
        self.assertEqual(p.order_quantity, 500)


@unittest.skipUnless(MODELS_PRESENT, "trained model files not found in AI_MODELS_DIR")
class AiApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        registry.register_models()
        cls.manager = User.objects.create_user("m", password="pass12345!", role=User.Role.MANAGER)
        cls.keeper = User.objects.create_user("k", password="pass12345!", role=User.Role.STOREKEEPER)
        cls.product = Product.objects.create(sku="SKU-0001", name="Demo", category="Food", abc_class="A")
        sup = Supplier.objects.create(code="SUP-001", name="S1")
        SupplierProduct.objects.create(supplier=sup, product=cls.product, unit_price=10,
                                       promised_lead_time_days=7, is_preferred=True)
        end = date(2026, 11, 22)
        DemandHistory.objects.bulk_create(
            DemandHistory(product=cls.product, date=end - timedelta(days=i), quantity=30 + i % 5)
            for i in range(30)
        )

    def test_predict_demand_endpoint(self):
        self.client.force_authenticate(self.manager)
        row = {"product_id": "SKU-0001", "product_category": "Food", "promotion_flag": 0,
               "actual_demand_qty": 30, "lag_1": 31, "lag_7": 29, "mean_7": 30, "mean_14": 30,
               "day_of_week": 0, "month": 11, "day_of_year": 326}
        r = self.client.post(reverse("ai-predict", args=["demand"]), {"rows": [row]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        pred = r.data["predictions"][0]
        self.assertLessEqual(pred["p10"], pred["p90"])

    def test_missing_feature_returns_400(self):
        self.client.force_authenticate(self.manager)
        r = self.client.post(reverse("ai-predict", args=["risk"]), {"rows": [{"closing_stock": 5}]},
                             format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Missing features", r.data["detail"])

    def test_assess_runs_full_pipeline(self):
        self.client.force_authenticate(self.manager)
        r = self.client.post(reverse("ai-assess"), {"product": self.product.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        result = r.data["results"][0]
        self.assertIn(result["risk"]["risk_class"], ["High", "Medium", "Low"])
        # No stock in the ledger, so the product should not be classed as Low risk
        self.assertNotEqual(result["risk"]["risk_class"], "Low")
        self.assertEqual(RiskPrediction.objects.count(), 1)

    def test_storekeeper_cannot_run_assessment(self):
        self.client.force_authenticate(self.keeper)
        r = self.client.post(reverse("ai-assess"), {}, format="json")
        self.assertEqual(r.status_code, 403)


@unittest.skipUnless(MODELS_PRESENT, "trained model files not found in AI_MODELS_DIR")
class KnownProductsTests(APITestCase):
    def test_lists_trained_skus_and_categories(self):
        registry.register_models()
        self.client.force_authenticate(User.objects.create_user("a", password="pass12345!", role=User.Role.ADMIN))
        r = self.client.get(reverse("ai-known-products"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("SKU-0001", r.data["skus"])
        self.assertEqual(len(r.data["skus"]), 30)
        self.assertEqual(r.data["categories"], ["Clothing", "Electronics", "Food", "Household", "Industrial"])
        self.assertIn("SUP-001", r.data["suppliers"])
