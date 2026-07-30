from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import make_password
from rest_framework import exceptions, status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from accounts.pos_sessions import create_pos_session
from catalog.models import Product
from inventory.models import InventoryBalance
from pos.models import DiscountApproval, PaymentMethod, Sale, SaleStatus
from pos.services import close_shift, create_discount_approval, create_return, create_sale, open_shift


class PosTests(APITestCase):
    def setUp(self):
        self.cashier = User.objects.create_user(
            email="cashier2@example.com",
            username="cashier2",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("1234"),
        )
        self.manager = User.objects.create_user(
            email="manager2@example.com",
            username="manager2",
            password="ManagerPass123!",
            role=UserRole.MANAGER,
            approval_pin_hash=make_password("5678"),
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
        self.client.cookies[settings.POS_SESSION_COOKIE] = create_pos_session(self.cashier)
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

    def test_new_sale_omits_tax_and_stores_zero_with_correct_cash_total(self):
        response = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [
                    {
                        "product_id": str(self.product.id),
                        "qty": "2",
                        "unit_price": "20",
                    }
                ],
                "payments": [
                    {"method": "cash", "amount": "40", "provider_ref": ""}
                ],
            },
            format="json",
            HTTP_X_IDEMPOTENCY_KEY="zero-tax-sale",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        sale = Sale.objects.get(id=response.data["id"])
        self.assertEqual(sale.subtotal, Decimal("40.00"))
        self.assertEqual(sale.tax, Decimal("0.00"))
        self.assertEqual(sale.discount, Decimal("0.00"))
        self.assertEqual(sale.total, Decimal("40.00"))
        self.assertEqual(sale.paid_total, Decimal("40.00"))
        self.assertEqual(sale.payments.get().amount, Decimal("40.00"))

    def test_nonzero_client_tax_is_rejected_at_api_and_service_layers(self):
        payload = {
            "items": [
                {
                    "product_id": str(self.product.id),
                    "qty": "1",
                    "unit_price": "20",
                }
            ],
            "payments": [
                {"method": "cash", "amount": "20", "provider_ref": ""}
            ],
            "tax": "5.00",
        }
        response = self.client.post(
            "/api/v1/pos/sales",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("New sales must have tax 0", str(response.data))
        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("50"),
        )

        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[
                    {
                        "product_id": self.product.id,
                        "qty": Decimal("1"),
                        "unit_price": Decimal("20"),
                    }
                ],
                payments_data=[
                    {"method": PaymentMethod.CASH, "amount": Decimal("20")}
                ],
                tax=Decimal("5.00"),
            )
        self.assertEqual(Sale.objects.count(), 0)

    def test_nonzero_tax_cannot_be_added_to_discount_approval(self):
        response = self.client.post(
            "/api/v1/pos/discount-approvals",
            {
                "items": [
                    {
                        "product_id": str(self.product.id),
                        "qty": "1",
                        "unit_price": "20",
                    }
                ],
                "tax": "2.00",
                "discount": "5",
                "reason": "Display item",
                "manager_email": self.manager.email,
                "manager_pin": "5678",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("New sales must have tax 0", str(response.data))
        self.assertEqual(DiscountApproval.objects.count(), 0)

    def test_unverified_card_and_mobile_money_payments_are_rejected_without_stock_movement(self):
        for method in (PaymentMethod.CARD, PaymentMethod.MOBILE_MONEY):
            with self.subTest(method=method):
                response = self.client.post(
                    "/api/v1/pos/sales",
                    {
                        "items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}],
                        "payments": [{"method": method, "amount": "20", "provider_ref": "forged-reference"}],
                        "tax": "0",
                    },
                    format="json",
                )

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(Sale.objects.count(), 0)
                self.assertEqual(
                    InventoryBalance.objects.get(product=self.product).quantity_on_hand,
                    Decimal("50"),
                )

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

    def test_shift_close_uses_cash_and_refunds(self):
        from pos.models import CashierShift
        CashierShift.objects.filter(cashier=self.cashier).delete()
        shift = open_shift(cashier=self.cashier, opening_float=Decimal("100"))
        sale = create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
            payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("40")}],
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
        approval = create_discount_approval(
            cashier=self.cashier,
            approved_by=self.manager,
            items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
            discount=Decimal("10"),
            reason="Damaged display item",
        )
        sale = create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
            payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("30")}],
            discount_approval_id=approval.id,
        )
        sale_item = sale.items.first()

        return_record = create_return(
            cashier=self.cashier,
            sale=sale,
            reason="Discounted return",
            items_data=[{"sale_item_id": sale_item.id, "qty": Decimal("1")}],
        )

        self.assertEqual(return_record.refund_total, Decimal("15.00"))
        self.assertEqual(sale.tax, Decimal("0.00"))
        self.assertEqual(sale.total, Decimal("30.00"))
        self.assertEqual(sale.paid_total, Decimal("30.00"))

    def test_inactive_product_cannot_be_sold(self):
        self.product.is_active = False
        self.product.save(update_fields=["is_active", "updated_at"])

        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("1"), "unit_price": Decimal("20")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("20")}],
            )

    def test_direct_discount_is_rejected_without_stock_movement(self):
        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("1"), "unit_price": Decimal("20")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("10")}],
                discount=Decimal("10"),
            )

        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("50"))

    def test_item_price_override_is_rejected_for_cashier(self):
        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("1"), "unit_price": Decimal("1")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("1")}],
            )

        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("50"))

    def test_manager_approval_is_bound_to_cart_and_single_use(self):
        approval = create_discount_approval(
            cashier=self.cashier,
            approved_by=self.manager,
            items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
            discount=Decimal("5"),
            reason="Customer loyalty offer",
        )

        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("1"), "unit_price": Decimal("20")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("15")}],
                discount_approval_id=approval.id,
            )

        sale = create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
            payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("35")}],
            discount_approval_id=approval.id,
        )
        approval.refresh_from_db()
        self.assertEqual(sale.discount, Decimal("5.00"))
        self.assertEqual(sale.total, Decimal("35.00"))
        self.assertEqual(approval.sale_id, sale.id)
        self.assertIsNotNone(approval.consumed_at)

        with self.assertRaises(exceptions.ValidationError):
            create_sale(
                cashier=self.cashier,
                items_data=[{"product_id": self.product.id, "qty": Decimal("2"), "unit_price": Decimal("20")}],
                payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("35")}],
                discount_approval_id=approval.id,
            )

    def test_discount_approval_api_requires_manager_approval_pin_and_uses_one_time_id(self):
        approval_response = self.client.post(
            "/api/v1/pos/discount-approvals",
            {
                "items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}],
                "discount": "5",
                "reason": "Display item",
                "manager_email": self.manager.email,
                "manager_pin": "5678",
            },
            format="json",
        )
        self.assertEqual(approval_response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("manager_pin", approval_response.data)

        sale_response = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}],
                "payments": [{"method": "cash", "amount": "15", "provider_ref": ""}],
                "discount_approval_id": approval_response.data["id"],
            },
            format="json",
        )
        self.assertEqual(sale_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(sale_response.data["discount"], "5.00")
        self.assertEqual(sale_response.data["tax"], "0.00")
        self.assertEqual(sale_response.data["total"], "15.00")
        self.assertEqual(sale_response.data["paid_total"], "15.00")

    def test_historical_sale_tax_is_preserved_and_receipt_remains_accurate(self):
        historical_sale = Sale.objects.create(
            receipt_no="R-HISTORICAL-TAX",
            cashier=self.cashier,
            status=SaleStatus.PAID,
            subtotal=Decimal("20.00"),
            tax=Decimal("2.00"),
            discount=Decimal("0.00"),
            total=Decimal("22.00"),
            paid_total=Decimal("22.00"),
        )

        new_sale = create_sale(
            cashier=self.cashier,
            items_data=[
                {
                    "product_id": self.product.id,
                    "qty": Decimal("1"),
                    "unit_price": Decimal("20"),
                }
            ],
            payments_data=[
                {"method": PaymentMethod.CASH, "amount": Decimal("20")}
            ],
        )

        historical_sale.refresh_from_db()
        self.assertEqual(historical_sale.tax, Decimal("2.00"))
        self.assertEqual(historical_sale.total, Decimal("22.00"))
        self.assertEqual(new_sale.tax, Decimal("0.00"))

        receipt = self.client.get(
            f"/api/v1/pos/receipts/{historical_sale.id}"
        )
        self.assertEqual(receipt.status_code, status.HTTP_200_OK)
        self.assertEqual(receipt.data["tax"], "2.00")
        self.assertEqual(receipt.data["total"], "22.00")

    def test_pos_sale_endpoint_requires_terminal_session(self):
        del self.client.cookies[settings.POS_SESSION_COOKIE]
        response = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}],
                "payments": [{"method": "cash", "amount": "20", "provider_ref": ""}],
                "tax": "0",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Sale.objects.count(), 0)
