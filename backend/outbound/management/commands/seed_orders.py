"""Demo purchase and sales orders, so every role has work waiting (run after seed_demo)."""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from inbound import services as inbound
from inbound.models import POLine, PurchaseOrder
from masterdata.models import Customer, Product, SupplierProduct, Warehouse
from outbound import services as outbound
from outbound.models import SalesOrder, SOLine


class Command(BaseCommand):
    help = "Create demo purchase orders (draft and approved) and sales orders (draft, allocated, high priority)."

    @transaction.atomic
    def handle(self, *args, **opts):
        if PurchaseOrder.objects.exists() or SalesOrder.objects.exists():
            self.stdout.write(self.style.WARNING("Orders already exist; nothing created."))
            return
        manager = User.objects.filter(role=User.Role.MANAGER, is_active=True).first()
        wh = Warehouse.objects.first()
        if not (manager and wh):
            self.stdout.write(self.style.ERROR("Run seed_demo first."))
            return
        today = timezone.localdate()

        # Purchase orders: one approved (to receive), one draft (to approve)
        made = []
        for sku, approve in (("SKU-0010", True), ("SKU-0012", True), ("SKU-0008", False)):
            sp = SupplierProduct.objects.filter(product__sku=sku).order_by("-is_preferred").first()
            if not sp:
                continue
            po = PurchaseOrder.objects.create(supplier=sp.supplier, warehouse=wh, created_by=manager,
                                              notes="Demo order")
            POLine.objects.create(purchase_order=po, product=sp.product, unit_price=sp.unit_price,
                                  quantity_ordered=max(sp.min_order_qty, 200))
            if approve:
                inbound.approve(po, manager)
            made.append(f"{po.number} ({po.status.lower()})")

        # Sales orders
        customers = list(Customer.objects.all()[:3])
        specs = [
            (customers[0], "HIGH", today + timedelta(days=1), [("SKU-0001", 40), ("SKU-0003", 25)], True),
            (customers[1], "NORMAL", today + timedelta(days=3), [("SKU-0005", 60)], True),
            (customers[2], "LOW", today + timedelta(days=7), [("SKU-0021", 30), ("SKU-0028", 50)], False),
        ]
        for customer, priority, promised, lines, allocate in specs:
            so = SalesOrder.objects.create(customer=customer, warehouse=wh, priority=priority,
                                           promised_date=promised, created_by=manager, notes="Demo order")
            for sku, qty in lines:
                SOLine.objects.create(sales_order=so, product=Product.objects.get(sku=sku), quantity=qty)
            if allocate:
                outbound.allocate(so, manager)
            made.append(f"{so.number} ({so.status.lower()}, {priority.lower()})")

        self.stdout.write(self.style.SUCCESS("Created " + ", ".join(made) + "."))
