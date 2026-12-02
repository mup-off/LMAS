from django.core.management.base import BaseCommand
from django.utils.dateparse import parse_date

from ai_engine import pipeline
from masterdata.models import Product


class Command(BaseCommand):
    help = "Run Models 1 → 2 → reorder policy → 3 for every active product (the nightly job)."

    def add_arguments(self, parser):
        parser.add_argument("--sku", help="Only this product")
        parser.add_argument("--as-of", help="Date (YYYY-MM-DD); defaults to each product's latest demand date")

    def handle(self, *args, **opts):
        products = Product.objects.filter(is_active=True)
        if opts["sku"]:
            products = products.filter(sku=opts["sku"])
        as_of = parse_date(opts["as_of"]) if opts["as_of"] else None

        ok = failed = 0
        for product in products:
            day = as_of or pipeline.latest_demand_date(product)
            try:
                if day is None:
                    raise pipeline.PipelineError("no demand history")
                r = pipeline.assess_product(product, day)
            except Exception as exc:  # report and continue with the next product
                failed += 1
                self.stdout.write(self.style.ERROR(f"{product.sku}: {exc}"))
                continue
            ok += 1
            self.stdout.write(
                f"{r['product']} {r['as_of']}: stock {r['closing_stock']}, "
                f"7-day demand {r['forecast']['predicted_demand']} "
                f"[{r['forecast']['p10']}-{r['forecast']['p90']}], "
                f"lead time {r['lead_time']['predicted_lead_time_days']}d "
                f"(P90 {r['lead_time']['p90_lead_time_days']}d), "
                f"SS {r['policy']['safety_stock']}, ROP {r['policy']['reorder_point']}, "
                f"Q {r['policy']['order_quantity']}, risk {r['risk']['risk_class']}"
            )
        from replenishment.services import generate
        proposed = len(generate()) if ok else 0
        self.stdout.write(self.style.SUCCESS(f"Done: {ok} assessed, {failed} failed, "
                                             f"{proposed} replenishment recommendations proposed."))
