# Generated manually for the database-backed PIN lockout policy.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_possession_user_approval_pin"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="approval_pin_failed_attempts",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="user",
            name="approval_pin_locked_until",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="user",
            name="cashier_pin_failed_attempts",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="user",
            name="cashier_pin_locked_until",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
