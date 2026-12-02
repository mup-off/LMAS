"""Load synthetic demo data that matches the codes the AI models were trained on
(SKU-0001..SKU-0030, SUP-001..SUP-008, 5 categories)."""
import math
import random
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from ai_engine.models import DemandHistory
from inventory.models import Lot, StockMovement
from inventory.services import record_movement
from masterdata.models import Customer, Location, Product, Supplier, SupplierProduct, Warehouse

CATEGORIES = ["Clothing", "Electronics", "Food", "Household", "Industrial"]
T = StockMovement.Type


class Command(BaseCommand):
    help = "Create demo users, master data, 120 days of demand history and opening stock."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Lmas@2026", help="Password for the demo users")
        parser.add_argument("--days", type=int, default=120, help="Days of demand history")
        parser.add_argument("--end-date", default=None, help="Last history date (YYYY-MM-DD), default today")

    @transaction.atomic
    def handle(self, *args, **opts):
        # One demo user per role (missing ones are added even when the rest of the data exists).
        users = {}
        for username, role in [("admin", User.Role.ADMIN), ("manager", User.Role.MANAGER),
                               ("storekeeper", User.Role.STOREKEEPER), ("procurement", User.Role.PROCUREMENT),
                               ("dispatcher", User.Role.DISPATCHER)]:
            user, created = User.objects.get_or_create(username=username, defaults={"role": role})
            if created:
                user.set_password(opts["password"])
                if role == User.Role.ADMIN:
                    user.is_staff = user.is_superuser = True
                user.save()
                self.stdout.write(f"Created demo user {username} ({user.get_role_display()}).")
            users[role] = user

        if Product.objects.exists():
            self._supplier_user(opts["password"])
            self.stdout.write(self.style.WARNING("Products already exist; demo data not loaded."))
            return
        rng = random.Random(42)

        wh = Warehouse.objects.create(code="WH-01", name="Kigali Main Warehouse", address="Kigali")
        dock = Location.objects.create(warehouse=wh, code="DOCK", kind=Location.Kind.RECEIVING)
        Location.objects.create(warehouse=wh, code="STAGE", kind=Location.Kind.STAGING)
        bins = [Location.objects.create(warehouse=wh, code=f"{z}-{a:02d}-{b:02d}", zone=z,
                                        aisle=f"{a:02d}", bin=f"{b:02d}")
                for z in "AB" for a in (1, 2) for b in (1, 2, 3)]

        suppliers = [Supplier.objects.create(code=f"SUP-{i:03d}", name=f"Demo Supplier {i}")
                     for i in range(1, 9)]
        for i in range(1, 6):
            Customer.objects.create(code=f"CUS-{i:03d}", name=f"Demo Customer {i}")

        end = date.fromisoformat(opts["end_date"]) if opts["end_date"] else date.today()
        days = opts["days"]
        for i in range(1, 31):
            cost = Decimal(rng.randint(5, 200))
            product = Product.objects.create(
                sku=f"SKU-{i:04d}", name=f"Demo Product {i}", category=CATEGORIES[(i - 1) % 5],
                unit_cost=cost, holding_cost_per_year=(cost * Decimal("0.25")).quantize(Decimal("0.01")),
                ordering_cost=Decimal("50"), abc_class="ABC"[min((i - 1) // 6, 2)],
            )
            for k, sup in enumerate(rng.sample(suppliers, 2)):
                SupplierProduct.objects.create(
                    supplier=sup, product=product, unit_price=cost, min_order_qty=rng.choice([10, 25, 50]),
                    promised_lead_time_days=rng.randint(3, 14), is_preferred=(k == 0),
                )

            # Daily demand: base level + weekly pattern + promotions + noise
            base = rng.uniform(15, 60)
            rows = []
            for d in range(days):
                day = end - timedelta(days=days - 1 - d)
                promo = rng.random() < 0.08
                level = base * (1 + 0.2 * math.sin(2 * math.pi * day.weekday() / 7)) * (1.5 if promo else 1)
                rows.append(DemandHistory(product=product, date=day, promotion_flag=promo,
                                          quantity=max(0, round(rng.gauss(level, level * 0.2)))))
            DemandHistory.objects.bulk_create(rows)

            # Opening stock between 3 and 30 days of demand, so risk levels vary
            qty = max(1, round(base * rng.uniform(3, 30)))
            lot = Lot.objects.create(product=product, lot_number=f"L-DEMO-{i:04d}",
                                     supplier=product.suppliers.first().supplier)
            keeper = users[User.Role.STOREKEEPER]
            record_movement(user=keeper, movement_type=T.RECEIVE, product=product, lot=lot,
                            quantity=qty, to_location=dock, reference="OPENING")
            record_movement(user=keeper, movement_type=T.PUTAWAY, product=product, lot=lot,
                            quantity=qty, from_location=dock, to_location=rng.choice(bins), reference="OPENING")

        self._supplier_user(opts["password"])
        self.stdout.write(self.style.SUCCESS(
            f"Demo data loaded: 30 products, 8 suppliers, {days} days of demand up to {end}. "
            f"Users admin, manager, storekeeper, procurement, dispatcher (password: {opts['password']})."
        ))

    def _supplier_user(self, password):
        """Demo supplier portal account for SUP-001."""
        supplier = Supplier.objects.filter(code="SUP-001").first()
        if supplier is None or User.objects.filter(username="supplier").exists():
            return
        user = User(username="supplier", role=User.Role.SUPPLIER, supplier=supplier, first_name="Supplier",
                    last_name="Portal")
        user.set_password(password)
        user.save()
        self.stdout.write(f"Created demo user supplier (Supplier portal for {supplier.code} {supplier.name}).")
