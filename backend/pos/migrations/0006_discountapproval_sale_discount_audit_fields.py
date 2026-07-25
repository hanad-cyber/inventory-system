# Generated manually to keep the production migration explicit and reviewable.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0005_return_idempotency_key_sale_forced_offline_sync_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="sale",
            name="discount_approved_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="approved_sale_discounts",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="sale",
            name="discount_reason",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.CreateModel(
            name="DiscountApproval",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("cart_fingerprint", models.CharField(max_length=64)),
                ("approved_subtotal", models.DecimalField(decimal_places=2, max_digits=12)),
                ("tax_amount", models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ("discount_amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("reason", models.CharField(max_length=255)),
                ("expires_at", models.DateTimeField()),
                ("consumed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "approved_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="discount_approvals_granted",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "cashier",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="discount_approvals_requested",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "sale",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="discount_approval",
                        to="pos.sale",
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="discountapproval",
            index=models.Index(fields=["cashier", "expires_at"], name="pos_discapp_cashier_exp_idx"),
        ),
        migrations.AddIndex(
            model_name="discountapproval",
            index=models.Index(fields=["approved_by", "created_at"], name="pos_discapp_mgr_created_idx"),
        ),
        migrations.AddConstraint(
            model_name="discountapproval",
            constraint=models.CheckConstraint(
                condition=models.Q(("approved_subtotal__gt", 0)),
                name="discountapproval_subtotal_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="discountapproval",
            constraint=models.CheckConstraint(
                condition=models.Q(("tax_amount__gte", 0)),
                name="discountapproval_tax_non_negative",
            ),
        ),
        migrations.AddConstraint(
            model_name="discountapproval",
            constraint=models.CheckConstraint(
                condition=models.Q(("discount_amount__gt", 0)),
                name="discountapproval_amount_positive",
            ),
        ),
    ]
