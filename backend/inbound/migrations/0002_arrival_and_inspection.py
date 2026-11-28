"""Split receiving into arrival and inspection.

Existing receipts were already put into stock, so they become ACCEPTED receipts whose
expected, received and accepted quantities all equal the old quantity, arriving on the day
they were recorded.
"""
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def convert_existing(apps, schema_editor):
    GoodsReceipt = apps.get_model("inbound", "GoodsReceipt")
    ReceiptLine = apps.get_model("inbound", "ReceiptLine")
    for receipt in GoodsReceipt.objects.select_related("purchase_order"):
        receipt.status = "ACCEPTED"
        receipt.arrival_date = django.utils.timezone.localtime(receipt.received_at).date()
        receipt.expected_date = receipt.purchase_order.expected_date
        receipt.inspected_at = receipt.received_at
        receipt.inspected_by_id = receipt.received_by_id
        receipt.save()
    for line in ReceiptLine.objects.all():
        line.quantity_expected = line.quantity_accepted
        line.quantity_received = line.quantity_accepted
        line.save()


class Migration(migrations.Migration):

    dependencies = [
        ("inbound", "0001_initial"),
        ("inventory", "0002_adjustmentrequest"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # Purchase order: closing short
        migrations.AlterField(
            model_name="purchaseorder", name="status",
            field=models.CharField(choices=[("DRAFT", "Draft"), ("APPROVED", "Approved (ordered)"),
                                            ("PARTIAL", "Partially received"), ("RECEIVED", "Received"),
                                            ("CLOSED", "Closed short"), ("CANCELLED", "Cancelled")],
                                   db_index=True, default="DRAFT", max_length=10),
        ),
        migrations.AlterField(
            model_name="purchaseorder", name="expected_date",
            field=models.DateField(blank=True, null=True, help_text=(
                "Expected delivery. Set by the Manager, or order date + the supplier's promised lead time")),
        ),
        migrations.AddField(model_name="purchaseorder", name="closed_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="purchaseorder", name="closed_by",
                            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                    related_name="+", to=settings.AUTH_USER_MODEL)),
        migrations.AddField(model_name="purchaseorder", name="close_reason", field=models.TextField(blank=True)),

        # Goods receipt: arrival, then inspection
        migrations.AddField(
            model_name="goodsreceipt", name="status",
            field=models.CharField(choices=[("ARRIVED", "Arrived, awaiting inspection"),
                                            ("ACCEPTED", "Inspected and accepted")],
                                   db_index=True, default="ARRIVED", max_length=10),
        ),
        migrations.AddField(model_name="goodsreceipt", name="arrival_date",
                            field=models.DateField(default=django.utils.timezone.localdate,
                                                   help_text="Actual delivery date")),
        migrations.AddField(model_name="goodsreceipt", name="expected_date",
                            field=models.DateField(blank=True, null=True,
                                                   help_text="The PO's expected date at arrival")),
        migrations.AddField(model_name="goodsreceipt", name="inspected_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="goodsreceipt", name="inspected_by",
                            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                    related_name="+", to=settings.AUTH_USER_MODEL)),
        migrations.AddField(model_name="goodsreceipt", name="inspection_notes", field=models.TextField(blank=True)),
        migrations.AlterField(model_name="goodsreceipt", name="received_at",
                              field=models.DateTimeField(auto_now_add=True,
                                                         help_text="When the arrival was recorded")),
        migrations.AlterModelOptions(name="goodsreceipt", options={"ordering": ["-arrival_date", "-received_at"]}),

        # Receipt line: expected / received / rejected / accepted
        migrations.RenameField(model_name="receiptline", old_name="quantity", new_name="quantity_accepted"),
        migrations.AlterField(model_name="receiptline", name="quantity_accepted",
                              field=models.PositiveIntegerField(default=0, help_text=(
                                  "Received minus rejected; added to stock"))),
        migrations.AddField(model_name="receiptline", name="quantity_expected",
                            field=models.PositiveIntegerField(default=0, help_text=(
                                "Outstanding on the PO when it arrived"))),
        migrations.AddField(model_name="receiptline", name="quantity_received",
                            field=models.PositiveIntegerField(blank=True, null=True,
                                                              help_text="Counted at inspection")),
        migrations.AddField(model_name="receiptline", name="quantity_rejected",
                            field=models.PositiveIntegerField(default=0)),
        migrations.AddField(
            model_name="receiptline", name="reject_reason",
            field=models.CharField(blank=True, max_length=12, choices=[
                ("DAMAGED", "Damaged"), ("WRONG_ITEM", "Wrong item"), ("EXPIRED", "Expired or short shelf life"),
                ("QUALITY", "Failed quality check"), ("OTHER", "Other")]),
        ),
        migrations.AlterField(model_name="receiptline", name="lot",
                              field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                      related_name="receipt_lines", to="inventory.lot")),
        migrations.AlterField(model_name="receiptline", name="movement",
                              field=models.OneToOneField(blank=True, null=True,
                                                         on_delete=django.db.models.deletion.PROTECT,
                                                         related_name="receipt_line", to="inventory.stockmovement")),

        migrations.RunPython(convert_existing, migrations.RunPython.noop),
    ]
