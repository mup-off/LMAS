from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User
from ai_engine.models import DemandHistory
from system.models import AuditLog

from .models import Product, Supplier, SupplierProduct


class ProductAdminTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("adm", password="pass12345!", role=User.Role.ADMIN)
        self.manager = User.objects.create_user("man", password="pass12345!", role=User.Role.MANAGER)
        self.s1 = Supplier.objects.create(code="SUP-001", name="One")
        self.s2 = Supplier.objects.create(code="SUP-002", name="Two")
        self.client.force_authenticate(self.admin)

    def test_admin_registers_product_with_suppliers(self):
        r = self.client.post(reverse("product-list"), {"sku": " sku-0100 ", "name": "Rice 5kg", "category": "Food",
                                                       "unit_cost": "12.50", "abc_class": "B"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["sku"], "SKU-0100")  # trimmed and upper-cased
        pid = r.data["id"]
        for sup, preferred in ((self.s1, True), (self.s2, False)):
            r = self.client.post(reverse("supplierproduct-list"), {
                "supplier": sup.pk, "product": pid, "unit_price": "11", "min_order_qty": 20,
                "promised_lead_time_days": 6, "is_preferred": preferred})
            self.assertEqual(r.status_code, 201, r.data)
        row = self.client.get(reverse("product-detail", args=[pid])).data
        self.assertEqual(row["supplier_count"], 2)
        self.assertEqual(row["history_days"], 0)
        self.assertTrue(AuditLog.objects.filter(action="CREATE", object_type="masterdata.Product").exists())

    def test_duplicate_sku_rejected(self):
        Product.objects.create(sku="SKU-0100", name="A", category="Food")
        r = self.client.post(reverse("product-list"), {"sku": "SKU-0100", "name": "B", "category": "Food"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("sku", r.data)

    def test_only_one_preferred_supplier(self):
        p = Product.objects.create(sku="SKU-0100", name="A", category="Food")
        a = SupplierProduct.objects.create(supplier=self.s1, product=p, unit_price=1, promised_lead_time_days=3,
                                           is_preferred=True)
        b = SupplierProduct.objects.create(supplier=self.s2, product=p, unit_price=1, promised_lead_time_days=3)
        r = self.client.patch(reverse("supplierproduct-detail", args=[b.pk]), {"is_preferred": True})
        self.assertEqual(r.status_code, 200)
        a.refresh_from_db()
        self.assertFalse(a.is_preferred)

    def test_history_days_counted(self):
        p = Product.objects.create(sku="SKU-0100", name="A", category="Food")
        from datetime import date, timedelta
        DemandHistory.objects.bulk_create(DemandHistory(product=p, date=date(2026, 1, 1) + timedelta(days=i), quantity=5)
                                          for i in range(10))
        self.assertEqual(self.client.get(reverse("product-detail", args=[p.pk])).data["history_days"], 10)

    def test_manager_cannot_change_products(self):
        self.client.force_authenticate(self.manager)
        r = self.client.post(reverse("product-list"), {"sku": "SKU-0101", "name": "B", "category": "Food"})
        self.assertEqual(r.status_code, 403)
        r = self.client.get(reverse("product-list"))
        self.assertEqual(r.status_code, 200)
