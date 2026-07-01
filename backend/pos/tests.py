from decimal import Decimal

from rest_framework import exceptions, status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from catalog.models import Product
from inventory.models import InventoryBalance
from pos.models import PaymentMethod, Sale
from pos.services import close_shift, create_return, create_sale, open_shift


class PosTests(APITestCase):
    def setUp(self):
        self.cashier = User.objects.create_user(
            email="cashier2@example.com",
            username="cashier2",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.product = Product.objects.create(
            sku="SKU-POS",
            name="POS Product",
            unit="pcs",
            selling_price=Decimal("20.00"),
        )
        balance = InventoryBalance.objects.get(product=self.product)
        balance.quantity_on_hand = Decimal("50")
        balance.save()
        self.client.force_authenticate(self.cashier)
        open_shift(cashier=self.cashier, opening_float=Decimal("100"))

    def test_paid_sale_decrements_stock(self):
        response = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [{"product_id": str(self.product.id), "qty": "2", "unit_price": "20"}],
                "payments": [{"method": "cash", "amount": "40", "provider_ref": ""}],
                "tax": "0",
                "discount": "0",
            },
            format="json",
            HTTP_X_IDEMPOTENCY_KEY="sale-1",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        balance = InventoryBalance.objects.get(product=self.product)
        self.assertEqual(balance.quantity_on_hand, Decimal("48"))

    def test_duplicate_idempotency_key_rejected(self):
        payload = {
            "items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}],
            "payments": [{"method": "cash", "amount": "20", "provider_ref": ""}],
            "tax": "0",
            "discount": "0",
        }
        first = self.client.post(
            "/api/v1/pos/sales",
            payload,
            format="json",
            HTTP_X_IDEMPOTENCY_KEY="dup-key",
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        second = self.client.post(
            "/api/v1/pos/sales",
            payload,
            format="json",
            HTTP_X_IDEMPOTENCY_KEY="dup-key",
        )
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data["id"], second.data["id"])

    def test_sale_overpayment_is_rejected(self):
        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("50")}],
            )

        balance = InventoryBalance.objects.get(product=self.product)
        self.assertEqual(balance.quantity_on_hand, Decimal("50"))

    def test_sale_insufficient_stock_is_rejected_before_sale_is_created(self):
        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("55"), "unit_price": Decimal("20")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("1100")}],
            )

        self.assertEqual(Sale.objects.count(), 0)
        balance = InventoryBalance.objects.get(product=self.product)
        self.assertEqual(balance.quantity_on_hand, Decimal("50"))

    def test_idempotency_key_does_not_allow_negative_stock(self):
        response = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [{"product_id": str(self.product.id), "qty": "55", "unit_price": "20"}],
                "payments": [{"method": "cash", "amount": "1100", "provider_ref": ""}],
                "tax": "0",
                "discount": "0",
            },
            format="json",
            HTTP_X_IDEMPOTENCY_KEY="offline-stock-bypass",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Sale.objects.count(), 0)
        balance = InventoryBalance.objects.get(product=self.product)
        self.assertEqual(balance.quantity_on_hand, Decimal("50"))

    def test_shift_close_uses_cash_only_and_refunds(self):
        from pos.models import CashierShift
        CashierShift.objects.filter(cashier=self.cashier).delete()
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        sale = create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": Decimal("5"), "unit_price": Decimal("20")}],
            payments_data=[
                {"method": PaymentMethod.CASH, "amount": Decimal("40")},
                {"method": PaymentMethod.CARD, "amount": Decimal("60")},
            ],
        )

        create_return(
            cashier=self.cashier,
            sale=sale,
            reason="Damaged item",
            items_data=[{"sale_item_id": sale.items.first().id, "qty": Decimal("1")}],
        )

        closed_shift = close_shift(cashier=self.cashier, counted_total=Decimal("120"))

        self.assertEqual(closed_shift.id, shift.id)
        self.assertEqual(closed_shift.expected_total, Decimal("120"))
        self.assertEqual(closed_shift.variance, Decimal("0"))

    def test_return_cannot_exceed_remaining_sold_quantity(self):
        sale = create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
            payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("40")}],
        )
        sale_item = sale.items.first()

        create_return(
            cashier=self.cashier,
            sale=sale,
            reason="First return",
            items_data=[{"sale_item_id": sale_item.id, "qty": Decimal("1")}],
        )

        with self.assertRaises(exceptions.ValidationError):
            create_return(
                cashier=self.cashier,
                sale=sale,
                reason="Second return exceeds remaining quantity",
                items_data=[{"sale_item_id": sale_item.id, "qty": Decimal("2")}],
            )

    def test_return_refund_is_prorated_for_discounted_sale(self):
        sale = create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
            payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("30")}],
            discount=Decimal("10"),
        )
        sale_item = sale.items.first()

        return_record = create_return(
            cashier=self.cashier,
            sale=sale,
            reason="Discounted return",
            items_data=[{"sale_item_id": sale_item.id, "qty": Decimal("1")}],
        )

        self.assertEqual(return_record.refund_total, Decimal("15.00"))

    def test_inactive_product_cannot_be_sold(self):
        self.product.is_active = False
        self.product.save(update_fields=["is_active", "updated_at"])

        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("1"), "unit_price": Decimal("20")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("20")}],
            )
