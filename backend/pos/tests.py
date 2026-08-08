from decimal import Decimal
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from rest_framework import exceptions, status
from rest_framework.test import APITestCase

from accounts.models import PosSession, User, UserRole
from accounts.pos_sessions import create_pos_session
from catalog.models import Product
from inventory.models import AuditEvent, InventoryBalance, StockTransaction, StockTransactionType
from pos.models import CashierShift, DiscountApproval, DiscountApprovalRequest, DiscountRequestStatus, PaymentMethod, Return, ReturnExchangeRequest, ReturnExchangeRequestStatus, Sale, SaleStatus
from pos.services import close_shift, create_discount_approval, create_discount_request, create_exchange, create_return, create_sale, open_shift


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
        self.pos_session = PosSession.objects.get(user=self.cashier, revoked_at__isnull=True)
        open_shift(cashier=self.cashier, opening_float=Decimal("100"))

    def discount_request_payload(self, *, quantity="1", discount="5", reason="Display item"):
        return {
            "items": [{"product_id": str(self.product.id), "qty": quantity}],
            "requested_discount": discount,
            "reason": reason,
        }

    def approve_discount_request(self, request_id):
        discount_request = DiscountApprovalRequest.objects.get(id=request_id)
        discount_request.status = DiscountRequestStatus.APPROVED
        discount_request.reviewed_by = self.manager
        discount_request.reviewed_at = timezone.now()
        discount_request.save(update_fields=["status", "reviewed_by", "reviewed_at"])
        return discount_request

    def create_pending_discount_request(self, *, reason="Display item", quantity="1"):
        self.client.force_authenticate(self.cashier)
        response = self.client.post(
            "/api/v1/pos/discount-requests",
            self.discount_request_payload(reason=reason, quantity=quantity),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.data["id"]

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

    def test_discount_request_requires_cashier_fields_without_manager_credentials(self):
        response = self.client.post(
            "/api/v1/pos/discount-requests",
            {
                "items": [
                    {
                        "product_id": str(self.product.id),
                        "qty": "1",
                        "unit_price": "20",
                    }
                ],
                "requested_discount": "5",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Reason is required", str(response.data))
        self.assertEqual(DiscountApprovalRequest.objects.count(), 0)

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

    def test_discount_request_api_uses_one_time_applied_request_id(self):
        request_response = self.client.post(
            "/api/v1/pos/discount-requests",
            {
                "items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}],
                "requested_discount": "5",
                "reason": "Display item",
            },
            format="json",
        )
        self.assertEqual(request_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(request_response.data["status"], DiscountRequestStatus.PENDING)

        discount_request = DiscountApprovalRequest.objects.get(id=request_response.data["id"])
        discount_request.status = DiscountRequestStatus.APPROVED
        discount_request.reviewed_by = self.manager
        discount_request.reviewed_at = timezone.now()
        discount_request.save(update_fields=["status", "reviewed_by", "reviewed_at"])
        apply_response = self.client.post(
            f"/api/v1/pos/discount-requests/{discount_request.id}/apply",
            {"items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}]},
            format="json",
        )
        self.assertEqual(apply_response.status_code, status.HTTP_200_OK)
        self.assertEqual(apply_response.data["status"], DiscountRequestStatus.APPLIED)

        sale_response = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [{"product_id": str(self.product.id), "qty": "1", "unit_price": "20"}],
                "payments": [{"method": "cash", "amount": "15", "provider_ref": ""}],
                "discount_request_id": request_response.data["id"],
            },
            format="json",
        )
        self.assertEqual(sale_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(sale_response.data["discount"], "5.00")
        self.assertEqual(sale_response.data["tax"], "0.00")
        self.assertEqual(sale_response.data["total"], "15.00")
        self.assertEqual(sale_response.data["paid_total"], "15.00")

    def test_discount_request_recalculates_server_total_and_prevents_duplicate_pending_cart(self):
        first = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(), format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data["cart_subtotal"], "20.00")
        self.assertEqual(first.data["requested_discount"], "5.00")
        self.assertEqual(first.data["final_total"], "15.00")
        self.assertEqual(len(DiscountApprovalRequest.objects.get(id=first.data["id"]).cart_fingerprint), 64)

        duplicate = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(), format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_200_OK)
        self.assertEqual(duplicate.data["id"], first.data["id"])
        self.assertEqual(DiscountApprovalRequest.objects.count(), 1)

    def test_discount_request_validates_amount_reason_and_open_shift(self):
        for payload, expected_message in (
            ({"items": [], "requested_discount": "5", "reason": "Display item"}, "Cart is empty"),
            (self.discount_request_payload(discount="0"), "Discount must be greater than zero"),
            (self.discount_request_payload(discount="21"), "Discount cannot exceed the cart total"),
            (self.discount_request_payload(reason=""), "Reason is required"),
        ):
            with self.subTest(expected_message=expected_message):
                response = self.client.post("/api/v1/pos/discount-requests", payload, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(expected_message, str(response.data))

        CashierShift.objects.filter(cashier=self.cashier, closed_at__isnull=True).update(closed_at=timezone.now())
        response = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Open a shift before requesting a discount", str(response.data))

    def test_cashier_can_only_view_and_cancel_own_pending_request(self):
        request_response = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(), format="json")
        request_id = request_response.data["id"]

        other_cashier = User.objects.create_user(
            email="cashier-other@example.com",
            username="cashier-other",
            password="StrongPass123!",
            role=UserRole.CASHIER,
            cashier_pin_hash=make_password("4321"),
        )
        other_session_token = create_pos_session(other_cashier)
        open_shift(cashier=other_cashier, opening_float=Decimal("20"))
        self.client.force_authenticate(other_cashier)
        self.client.cookies[settings.POS_SESSION_COOKIE] = other_session_token
        self.assertEqual(self.client.get(f"/api/v1/pos/discount-requests/{request_id}").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(f"/api/v1/pos/discount-requests/{request_id}/cancel", {}, format="json").status_code, status.HTTP_403_FORBIDDEN)

    def test_cashier_can_cancel_pending_once_and_request_expiry_is_reported(self):
        created = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(), format="json")
        request_id = created.data["id"]
        cancelled = self.client.post(f"/api/v1/pos/discount-requests/{request_id}/cancel", {}, format="json")
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        self.assertEqual(cancelled.data["status"], DiscountRequestStatus.CANCELLED)
        self.assertEqual(self.client.post(f"/api/v1/pos/discount-requests/{request_id}/cancel", {}, format="json").status_code, status.HTTP_400_BAD_REQUEST)

        second = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(reason="Second request"), format="json")
        discount_request = DiscountApprovalRequest.objects.get(id=second.data["id"])
        discount_request.expires_at = timezone.now() - timedelta(seconds=1)
        discount_request.save(update_fields=["expires_at"])
        expired = self.client.get(f"/api/v1/pos/discount-requests/{discount_request.id}")
        self.assertEqual(expired.status_code, status.HTTP_200_OK)
        self.assertEqual(expired.data["status"], DiscountRequestStatus.EXPIRED)

    def test_only_approved_exact_cart_on_same_terminal_can_be_applied_once(self):
        created = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(), format="json")
        discount_request = self.approve_discount_request(created.data["id"])

        pending = self.client.post(
            f"/api/v1/pos/discount-requests/{discount_request.id}/apply",
            {"items": [{"product_id": str(self.product.id), "qty": "2"}]},
            format="json",
        )
        self.assertEqual(pending.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cart changed. Send a new discount request", str(pending.data))
        discount_request.refresh_from_db()
        self.assertEqual(discount_request.status, DiscountRequestStatus.CANCELLED)

        second = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(reason="Second request"), format="json")
        second_request = self.approve_discount_request(second.data["id"])
        applied = self.client.post(
            f"/api/v1/pos/discount-requests/{second_request.id}/apply",
            {"items": [{"product_id": str(self.product.id), "qty": "1"}]},
            format="json",
        )
        self.assertEqual(applied.status_code, status.HTTP_200_OK)
        self.assertEqual(applied.data["status"], DiscountRequestStatus.APPLIED)
        self.assertEqual(
            self.client.post(
                f"/api/v1/pos/discount-requests/{second_request.id}/apply",
                {"items": [{"product_id": str(self.product.id), "qty": "1"}]},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_different_pos_session_cannot_apply_request_and_cashier_has_no_approval_routes(self):
        created = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(), format="json")
        discount_request = self.approve_discount_request(created.data["id"])
        new_session_token = create_pos_session(self.cashier)
        self.client.cookies[settings.POS_SESSION_COOKIE] = new_session_token
        response = self.client.post(
            f"/api/v1/pos/discount-requests/{discount_request.id}/apply",
            {"items": [{"product_id": str(self.product.id), "qty": "1"}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cart changed. Send a new discount request", str(response.data))
        self.assertEqual(
            self.client.post(f"/api/v1/pos/discount-requests/{discount_request.id}/approve", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_full_cart_discount_completes_a_zero_total_sale_once_applied(self):
        created = self.client.post(
            "/api/v1/pos/discount-requests",
            self.discount_request_payload(discount="20", reason="Approved giveaway"),
            format="json",
        )
        discount_request = self.approve_discount_request(created.data["id"])
        self.assertEqual(
            self.client.post(
                f"/api/v1/pos/discount-requests/{discount_request.id}/apply",
                {"items": [{"product_id": str(self.product.id), "qty": "1"}]},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )
        sale = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [{"product_id": str(self.product.id), "qty": "1"}],
                "payments": [],
                "discount_request_id": str(discount_request.id),
            },
            format="json",
        )
        self.assertEqual(sale.status_code, status.HTTP_201_CREATED)
        self.assertEqual(sale.data["total"], "0.00")

    def test_applied_discount_request_uses_discounted_cash_total_and_is_consumed_after_sale(self):
        created = self.client.post("/api/v1/pos/discount-requests", self.discount_request_payload(discount="5"), format="json")
        discount_request = self.approve_discount_request(created.data["id"])
        self.assertEqual(
            self.client.post(
                f"/api/v1/pos/discount-requests/{discount_request.id}/apply",
                {"items": [{"product_id": str(self.product.id), "qty": "1"}]},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )

        sale_response = self.client.post(
            "/api/v1/pos/sales",
            {
                "items": [{"product_id": str(self.product.id), "qty": "1"}],
                "payments": [{"method": "cash", "amount": "15.00"}],
                "discount_request_id": str(discount_request.id),
            },
            format="json",
        )

        self.assertEqual(sale_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(sale_response.data["subtotal"], "20.00")
        self.assertEqual(sale_response.data["discount"], "5.00")
        self.assertEqual(sale_response.data["total"], "15.00")
        discount_request.refresh_from_db()
        self.assertEqual(str(discount_request.sale_id), sale_response.data["id"])
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("49"))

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

    def create_sale_for_exchange(self, *, quantity=Decimal("1")):
        return create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": quantity, "unit_price": Decimal("20")}],
            payments_data=[{"method": PaymentMethod.CASH, "amount": quantity * Decimal("20")}],
        )

    def create_replacement_product(self, *, price=Decimal("30"), stock=Decimal("5")):
        product = Product.objects.create(
            sku=f"SKU-REPL-{Product.objects.count()}",
            name="Replacement Product",
            unit="pcs",
            selling_price=price,
        )
        balance = InventoryBalance.objects.get(product=product)
        balance.quantity_on_hand = stock
        balance.save(update_fields=["quantity_on_hand"])
        return product

    def test_sale_lookup_includes_return_status_and_remaining_returnable_quantity(self):
        sale = self.create_sale_for_exchange(quantity=Decimal("2"))
        create_return(
            cashier=self.cashier,
            sale=sale,
            reason="First return",
            items_data=[{"sale_item_id": sale.items.get().id, "qty": Decimal("1")}],
        )

        response = self.client.get("/api/v1/pos/sales/search?q=R-")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result = next(row for row in response.data["results"] if row["id"] == str(sale.id))
        self.assertEqual(result["return_status"], "partially_returned")
        self.assertEqual(Decimal(result["items"][0]["returned_quantity"]), Decimal("1"))
        self.assertEqual(Decimal(result["items"][0]["returnable_quantity"]), Decimal("1"))
        self.assertIn("return_deadline", result)

    def test_sellable_exchange_updates_each_stock_balance_once_and_calculates_payment_difference(self):
        original_sale = self.create_sale_for_exchange()
        replacement = self.create_replacement_product(price=Decimal("30"), stock=Decimal("5"))

        return_record, replacement_sale, _ = create_exchange(
            cashier=self.cashier,
            sale=original_sale,
            reason="Customer chose another product",
            items_data=[{"sale_item_id": original_sale.items.get().id, "qty": Decimal("1")}],
            replacement_items=[{"product_id": replacement.id, "qty": Decimal("1"), "unit_price": Decimal("30")}],
            condition="sellable",
            receipt_confirmed=True,
            idempotency_key="exchange-sellable-once",
        )

        self.assertEqual(return_record.refund_total, Decimal("20.00"))
        self.assertEqual(return_record.customer_difference, Decimal("10.00"))
        self.assertTrue(return_record.restocked)
        self.assertEqual(return_record.exchange_sale_id, replacement_sale.id)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("50"))
        self.assertEqual(InventoryBalance.objects.get(product=replacement).quantity_on_hand, Decimal("4"))
        self.assertTrue(StockTransaction.objects.filter(product=self.product, type=StockTransactionType.RETURN, reference_type="return").exists())
        self.assertTrue(StockTransaction.objects.filter(product=replacement, type=StockTransactionType.SALE, reference_type="exchange_sale").exists())

        repeated_return, repeated_sale, _ = create_exchange(
            cashier=self.cashier,
            sale=original_sale,
            reason="Ignored on idempotent replay",
            items_data=[{"sale_item_id": original_sale.items.get().id, "qty": Decimal("1")}],
            replacement_items=[{"product_id": replacement.id, "qty": Decimal("1"), "unit_price": Decimal("30")}],
            condition="sellable",
            receipt_confirmed=True,
            idempotency_key="exchange-sellable-once",
        )
        self.assertEqual(repeated_return.id, return_record.id)
        self.assertEqual(repeated_sale.id, replacement_sale.id)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("50"))
        self.assertEqual(InventoryBalance.objects.get(product=replacement).quantity_on_hand, Decimal("4"))

    def test_opened_resellable_item_does_not_require_manager_and_returns_to_stock(self):
        sale = self.create_sale_for_exchange()
        return_record, _, _ = create_exchange(
            cashier=self.cashier,
            sale=sale,
            reason="Box opened",
            items_data=[{"sale_item_id": sale.items.get().id, "qty": Decimal("1")}],
            replacement_items=[],
            condition="opened_sellable",
            receipt_confirmed=True,
        )
        self.assertTrue(return_record.restocked)
        self.assertIsNone(return_record.approved_by)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("50"))

    def test_damaged_return_is_audited_without_adding_normal_sellable_stock(self):
        sale = self.create_sale_for_exchange()

        return_record, _, _ = create_exchange(
            cashier=self.cashier,
            sale=sale,
            reason="Damaged on arrival",
            items_data=[{"sale_item_id": sale.items.get().id, "qty": Decimal("1")}],
            replacement_items=[],
            condition="damaged",
            receipt_confirmed=True,
            approved_by=self.manager,
            approval_reason="Approved as damaged return",
        )

        self.assertFalse(return_record.restocked)
        self.assertEqual(return_record.condition, "damaged")
        self.assertIn("Condition: damaged", return_record.exception_reason)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("49"))

    def test_damaged_exchange_request_is_manager_reviewed_then_completed_with_multiple_replacements(self):
        sale = self.create_sale_for_exchange()
        laptop = self.create_replacement_product(price=Decimal("15"), stock=Decimal("3"))
        mouse = self.create_replacement_product(price=Decimal("5"), stock=Decimal("4"))
        request_response = self.client.post(
            "/api/v1/pos/return-exchange-requests",
            {
                "sale_id": str(sale.id), "reason": "Camera is faulty", "condition": "damaged", "receipt_confirmed": True,
                "items": [{"sale_item_id": str(sale.items.get().id), "qty": "1"}],
                "replacement_items": [
                    {"product_id": str(laptop.id), "qty": "1", "unit_price": "15"},
                    {"product_id": str(mouse.id), "qty": "2", "unit_price": "5"},
                ],
            }, format="json",
        )
        self.assertEqual(request_response.status_code, status.HTTP_201_CREATED)
        request_id = request_response.data["id"]
        self.assertEqual(request_response.data["status"], ReturnExchangeRequestStatus.PENDING)

        self.client.force_authenticate(self.manager)
        approved = self.client.post(f"/api/v1/pos/return-exchange-requests/{request_id}/approve", {}, format="json")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)
        self.assertEqual(approved.data["status"], ReturnExchangeRequestStatus.APPROVED)

        self.client.force_authenticate(self.cashier)
        completed = self.client.post(f"/api/v1/pos/return-exchange-requests/{request_id}/complete", {}, format="json", HTTP_X_IDEMPOTENCY_KEY="approved-multi-exchange")
        self.assertEqual(completed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(completed.data["return"]["refund_total"], "20.00")
        self.assertEqual(completed.data["return"]["customer_difference"], "5.00")
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("49"))
        self.assertEqual(InventoryBalance.objects.get(product=laptop).quantity_on_hand, Decimal("2"))
        self.assertEqual(InventoryBalance.objects.get(product=mouse).quantity_on_hand, Decimal("2"))
        self.assertEqual(ReturnExchangeRequest.objects.get(id=request_id).status, ReturnExchangeRequestStatus.COMPLETED)
        self.assertTrue(AuditEvent.objects.filter(event_type="return_exchange_request_approved", entity_id=request_id).exists())

    def test_expired_exchange_is_blocked_without_manager_and_cannot_partially_change_stock(self):
        sale = self.create_sale_for_exchange()
        Sale.objects.filter(id=sale.id).update(created_at=timezone.now() - timedelta(days=8))
        sale.refresh_from_db()

        with self.assertRaises(exceptions.ValidationError):
            create_exchange(
                cashier=self.cashier,
                sale=sale,
                reason="Late return",
                items_data=[{"sale_item_id": sale.items.get().id, "qty": Decimal("1")}],
                replacement_items=[],
                condition="sellable",
                receipt_confirmed=True,
            )

        self.assertEqual(Return.objects.count(), 0)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("49"))

    def test_exchange_rolls_back_return_if_replacement_cannot_be_sold(self):
        sale = self.create_sale_for_exchange()
        unavailable_replacement = self.create_replacement_product(price=Decimal("30"), stock=Decimal("0"))

        with self.assertRaises(exceptions.ValidationError):
            create_exchange(
                cashier=self.cashier,
                sale=sale,
                reason="Wanted another item",
                items_data=[{"sale_item_id": sale.items.get().id, "qty": Decimal("1")}],
                replacement_items=[{"product_id": unavailable_replacement.id, "qty": Decimal("1"), "unit_price": Decimal("30")}],
                condition="sellable",
                receipt_confirmed=True,
                idempotency_key="exchange-rollback",
            )

        self.assertEqual(Return.objects.count(), 0)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("49"))
        self.assertEqual(InventoryBalance.objects.get(product=unavailable_replacement).quantity_on_hand, Decimal("0"))

    def test_cashier_cannot_complete_an_expired_exchange_without_manager_review(self):
        sale = self.create_sale_for_exchange()
        Sale.objects.filter(id=sale.id).update(created_at=timezone.now() - timedelta(days=8))

        response = self.client.post(
            "/api/v1/pos/exchanges",
            {
                "sale_id": str(sale.id),
                "reason": "Late return",
                "condition": "sellable",
                "receipt_confirmed": True,
                "items": [{"sale_item_id": str(sale.items.get().id), "qty": "1"}],
                "replacement_items": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Manager approval is required", str(response.data))
        self.assertEqual(Return.objects.count(), 0)

    def test_high_value_sellable_return_does_not_require_manager_approval(self):
        sale = create_sale(
            cashier=self.cashier,
            items_data=[{"product_id": self.product.id, "qty": Decimal("5"), "unit_price": Decimal("20")}],
            payments_data=[{"method": PaymentMethod.CASH, "amount": Decimal("100")}],
            customer_phone="0633821469",
        )

        return_record, _, _ = create_exchange(
            cashier=self.cashier,
            sale=sale,
            reason="Customer changed their mind",
            items_data=[{"sale_item_id": sale.items.get().id, "qty": Decimal("5")}],
            replacement_items=[],
            condition="sellable",
            receipt_confirmed=True,
        )

        self.assertIsNone(return_record.approved_by)
        self.assertTrue(return_record.restocked)
        self.assertEqual(return_record.refund_total, Decimal("100.00"))

    def test_expired_exchange_uses_manager_workspace_review_without_manager_pin(self):
        sale = self.create_sale_for_exchange()
        Sale.objects.filter(id=sale.id).update(created_at=timezone.now() - timedelta(days=8))

        response = self.client.post(
            "/api/v1/pos/return-exchange-requests",
            {
                "sale_id": str(sale.id),
                "reason": "Manager accepted the late return",
                "condition": "sellable",
                "receipt_confirmed": True,
                "items": [{"sale_item_id": str(sale.items.get().id), "qty": "1"}],
                "replacement_items": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        request_id = response.data["id"]
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(f"/api/v1/pos/return-exchange-requests/{request_id}/approve", {}, format="json").status_code, status.HTTP_200_OK)
        self.client.force_authenticate(self.cashier)
        completed = self.client.post(f"/api/v1/pos/return-exchange-requests/{request_id}/complete", {}, format="json")
        self.assertEqual(completed.status_code, status.HTTP_201_CREATED)
        return_record = Return.objects.get(id=completed.data["return"]["id"])
        self.assertEqual(return_record.approved_by_id, self.manager.id)

    def test_manager_and_admin_see_only_pending_non_expired_discount_request_count(self):
        request_id = self.create_pending_discount_request()
        expired_id = self.create_pending_discount_request(reason="Expired request", quantity="2")
        DiscountApprovalRequest.objects.filter(id=expired_id).update(expires_at=timezone.now() - timedelta(seconds=1))

        self.client.force_authenticate(self.manager)
        manager_queue = self.client.get("/api/v1/pos/discount-requests/pending-approvals")
        self.assertEqual(manager_queue.status_code, status.HTTP_200_OK)
        self.assertEqual(manager_queue.data["count"], 1)
        self.assertEqual(manager_queue.data["results"][0]["id"], request_id)
        self.assertEqual(manager_queue.data["results"][0]["cashier_email"], self.cashier.email)

        admin = User.objects.create_user(
            email="admin-discount@example.com",
            username="admin-discount",
            password="StrongPass123!",
            role=UserRole.ADMIN,
        )
        self.client.force_authenticate(admin)
        admin_queue = self.client.get("/api/v1/pos/discount-requests/pending-approvals")
        self.assertEqual(admin_queue.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_queue.data["count"], 1)
        self.assertEqual(DiscountApprovalRequest.objects.get(id=expired_id).status, DiscountRequestStatus.EXPIRED)

    def test_cashier_and_clerk_cannot_access_discount_approval_endpoints(self):
        request_id = self.create_pending_discount_request()
        for user in (self.cashier, User.objects.create_user(
            email="clerk-discount@example.com",
            username="clerk-discount",
            password="StrongPass123!",
            role=UserRole.CLERK,
        )):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user)
                self.assertEqual(self.client.get("/api/v1/pos/discount-requests/pending-approvals").status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(self.client.post(f"/api/v1/pos/discount-requests/{request_id}/approve", {}, format="json").status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(self.client.post(f"/api/v1/pos/discount-requests/{request_id}/reject", {}, format="json").status_code, status.HTTP_403_FORBIDDEN)

    def test_manager_approval_updates_cashier_status_and_audit_history(self):
        request_id = self.create_pending_discount_request()
        self.client.force_authenticate(self.manager)
        response = self.client.post(f"/api/v1/pos/discount-requests/{request_id}/approve", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], DiscountRequestStatus.APPROVED)
        self.assertEqual(response.data["reviewed_by_name"], self.manager.email)

        discount_request = DiscountApprovalRequest.objects.get(id=request_id)
        self.assertEqual(discount_request.reviewed_by_id, self.manager.id)
        self.assertIsNotNone(discount_request.reviewed_at)
        self.assertEqual(discount_request.rejection_reason, "")
        self.assertTrue(AuditEvent.objects.filter(event_type="discount_request_approved", entity_id=request_id).exists())

        self.client.force_authenticate(self.cashier)
        cashier_status = self.client.get(f"/api/v1/pos/discount-requests/{request_id}")
        self.assertEqual(cashier_status.status_code, status.HTTP_200_OK)
        self.assertEqual(cashier_status.data["status"], DiscountRequestStatus.APPROVED)

    def test_manager_can_reject_once_with_optional_reason_and_queue_updates_immediately(self):
        request_id = self.create_pending_discount_request()
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            f"/api/v1/pos/discount-requests/{request_id}/reject",
            {"rejection_reason": "Discount is not eligible today."},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], DiscountRequestStatus.REJECTED)
        self.assertEqual(response.data["rejection_reason"], "Discount is not eligible today.")
        self.assertEqual(self.client.get("/api/v1/pos/discount-requests/pending-approvals").data["count"], 0)
        self.assertTrue(AuditEvent.objects.filter(event_type="discount_request_rejected", entity_id=request_id).exists())

        duplicate = self.client.post(f"/api/v1/pos/discount-requests/{request_id}/approve", {}, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)

    def test_manager_cannot_review_expired_cancelled_or_applied_request(self):
        self.client.force_authenticate(self.cashier)
        expired_id = self.create_pending_discount_request(reason="Expired", quantity="2")
        cancelled_id = self.create_pending_discount_request(reason="Cancelled", quantity="3")
        applied_id = self.create_pending_discount_request(reason="Applied", quantity="4")
        DiscountApprovalRequest.objects.filter(id=expired_id).update(expires_at=timezone.now() - timedelta(seconds=1))
        DiscountApprovalRequest.objects.filter(id=cancelled_id).update(status=DiscountRequestStatus.CANCELLED)
        DiscountApprovalRequest.objects.filter(id=applied_id).update(status=DiscountRequestStatus.APPLIED, applied_at=timezone.now())

        self.client.force_authenticate(self.manager)
        for request_id in (expired_id, cancelled_id, applied_id):
            with self.subTest(request_id=request_id):
                response = self.client.post(f"/api/v1/pos/discount-requests/{request_id}/approve", {}, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(DiscountApprovalRequest.objects.get(id=expired_id).status, DiscountRequestStatus.EXPIRED)
