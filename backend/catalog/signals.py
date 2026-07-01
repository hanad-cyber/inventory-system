from decimal import Decimal

from django.db.models.signals import post_save
from django.dispatch import receiver

from catalog.models import Product
from inventory.models import InventoryBalance


@receiver(post_save, sender=Product)
def create_inventory_balance(sender, instance, created, **kwargs):
    """
    Ensure every product has an InventoryBalance record initialized to 0.
    Prevents AttributeError crashes in serializers and Missing rows in Dashboard analytics.
    """
    if created:
        InventoryBalance.objects.get_or_create(
            product=instance,
            defaults={"quantity_on_hand": Decimal("0")}
        )
