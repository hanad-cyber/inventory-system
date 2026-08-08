from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("inventory", "0007_stocktransaction_reference_note"),
    ]

    operations = [
        migrations.AlterField(
            model_name="purchaseorder",
            name="status",
            field=models.CharField(
                choices=[
                    ("draft", "Draft"),
                    ("pending_approval", "Pending Approval"),
                    ("rejected", "Rejected"),
                    ("ordered", "Ordered"),
                    ("partially_received", "Partially Received"),
                    ("received", "Received"),
                    ("cancelled", "Cancelled"),
                ],
                default="draft",
                max_length=24,
            ),
        ),
        migrations.AddField(model_name="purchaseorder", name="approved_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="purchaseorder", name="rejected_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="purchaseorder", name="rejection_reason", field=models.CharField(blank=True, max_length=500)),
        migrations.AddField(
            model_name="purchaseorder",
            name="approved_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=models.PROTECT, related_name="purchase_orders_approved", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="purchaseorder",
            name="rejected_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=models.PROTECT, related_name="purchase_orders_rejected", to=settings.AUTH_USER_MODEL),
        ),
    ]
