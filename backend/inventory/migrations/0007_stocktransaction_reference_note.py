from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0006_purchase_order_reliability")]

    operations = [
        migrations.AddField(
            model_name="stocktransaction",
            name="reference_note",
            field=models.CharField(blank=True, max_length=255),
        ),
    ]
