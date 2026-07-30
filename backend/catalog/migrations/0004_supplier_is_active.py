from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0003_product_requires_serial_number"),
    ]

    operations = [
        migrations.AddField(
            model_name="supplier",
            name="is_active",
            field=models.BooleanField(default=True),
        ),
        migrations.AddIndex(
            model_name="supplier",
            index=models.Index(
                fields=["is_active", "name"],
                name="catalog_sup_active_name_idx",
            ),
        ),
    ]
