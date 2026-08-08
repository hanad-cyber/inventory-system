from decimal import Decimal

from django.db import IntegrityError
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from catalog.models import Product, Supplier
from inventory.models import InventoryBalance, PurchaseOrderStatus, StockTransactionType
from inventory.services import apply_stock_movement


class InventoryTransactionTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="manager-inventory@example.com",
            username="manager-inventory",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.product = Product.objects.create(
            sku="SKU-1",
            name="Test Product",
            unit="pcs",
            selling_price=Decimal("100.00"),
        )
        self.client.force_authenticate(self.user)

    def test_purchase_and_issue_flow(self):
        purchase = self.client.post(
            "/api/v1/transactions/purchase",
            {
                "product_id": str(self.product.id),
                "qty": "10",
                "unit_cost": "50",
                "reason": "initial",
            },
            format="json",
        )
        self.assertEqual(purchase.status_code, status.HTTP_201_CREATED)

        issue = self.client.post(
            "/api/v1/transactions/issue",
            {"product_id": str(self.product.id), "qty": "4", "reason": "dispatch"},
            format="json",
        )
        self.assertEqual(issue.status_code, status.HTTP_201_CREATED)

        balance = InventoryBalance.objects.get(product=self.product)
        self.assertEqual(balance.quantity_on_hand, Decimal("6"))
        issue_transaction = self.product.stock_transactions.get(type=StockTransactionType.ISSUE)
        self.assertEqual(issue_transaction.unit_cost, Decimal("50"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.avg_cost, Decimal("50"))

    def test_prevent_negative_stock(self):
        issue = self.client.post(
            "/api/v1/transactions/issue",
            {"product_id": str(self.product.id), "qty": "1", "reason": "invalid"},
            format="json",
        )
        self.assertEqual(issue.status_code, status.HTTP_400_BAD_REQUEST)

    def test_manual_movement_requires_reason_and_other_explanation(self):
        missing = self.client.post(
            "/api/v1/transactions/purchase",
            {"product_id": str(self.product.id), "qty": "1", "unit_cost": "5"},
            format="json",
        )
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)
        unexplained = self.client.post(
            "/api/v1/transactions/purchase",
            {"product_id": str(self.product.id), "qty": "1", "unit_cost": "5", "reason": "Other"},
            format="json",
        )
        self.assertEqual(unexplained.status_code, status.HTTP_400_BAD_REQUEST)

    def test_manual_reference_and_audit_details_are_returned(self):
        response = self.client.post(
            "/api/v1/transactions/purchase",
            {
                "product_id": str(self.product.id),
                "qty": "3",
                "unit_cost": "5",
                "reason": "Opening Stock",
                "reference_no": "COUNT-2026-08",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        history = self.client.get("/api/v1/transactions")
        movement = history.data["results"][0]
        self.assertEqual(movement["movement_label"], "Manual Adjustment In")
        self.assertEqual(movement["reference_note"], "COUNT-2026-08")
        self.assertEqual(movement["previous_stock"], "0.00")
        self.assertEqual(movement["new_stock"], "3.00")
        self.assertEqual(movement["performed_by_name"], self.user.email)

    def test_business_labels_search_and_type_filters(self):
        apply_stock_movement(
            product=self.product,
            qty_delta=Decimal("10"),
            movement_type=StockTransactionType.PURCHASE,
            performed_by=self.user,
            unit_cost=Decimal("5"),
            reason="Supplier delivery",
            reference_type="purchase_order",
        )
        apply_stock_movement(
            product=self.product,
            qty_delta=Decimal("-2"),
            movement_type=StockTransactionType.SALE,
            performed_by=self.user,
            reason="Sale test",
            reference_type="sale",
        )
        apply_stock_movement(
            product=self.product,
            qty_delta=Decimal("1"),
            movement_type=StockTransactionType.RETURN,
            performed_by=self.user,
            reason="Return test",
            reference_type="return",
        )
        labels = {item["movement_label"] for item in self.client.get("/api/v1/transactions").data["results"]}
        self.assertTrue({"Purchase", "Sale", "Return"}.issubset(labels))
        purchases = self.client.get("/api/v1/transactions?type_group=purchase&search=SKU-1")
        self.assertEqual(purchases.data["count"], 1)
        self.assertEqual(purchases.data["results"][0]["movement_label"], "Purchase")
        no_match = self.client.get("/api/v1/transactions?search=does-not-exist")
        self.assertEqual(no_match.data["count"], 0)

    def test_cashier_cannot_post_manual_movements(self):
        cashier = User.objects.create_user(
            email="cashier-inventory@example.com",
            username="cashier-inventory",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.client.force_authenticate(cashier)
        response = self.client.post(
            "/api/v1/transactions/purchase",
            {"product_id": str(self.product.id), "qty": "1", "unit_cost": "5", "reason": "Opening Stock"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_inventory_balance_cannot_be_forced_negative(self):
        balance = InventoryBalance.objects.get(product=self.product)
        balance.quantity_on_hand = Decimal("3")
        balance.save()

        with self.assertRaises(IntegrityError):
            InventoryBalance.objects.filter(product=self.product).update(quantity_on_hand=Decimal("-1"))

    def test_list_clamps_invalid_page_size(self):
        response = self.client.get("/api/v1/transactions?page_size=0")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["page_size"], 1)

    def test_list_uses_default_page_size_for_non_numeric_value(self):
        response = self.client.get("/api/v1/transactions?page_size=bad")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["page_size"], 50)


class StockTakeAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="manager@example.com",
            username="manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.product = Product.objects.create(
            sku="COUNT-1",
            name="Cycle Count Item",
            unit="pcs",
            selling_price=Decimal("50.00"),
        )
        balance = InventoryBalance.objects.get(product=self.product)
        balance.quantity_on_hand = Decimal("10")
        balance.save()
        self.client.force_authenticate(self.user)

    def test_complete_stock_take_applies_adjustment(self):
        create_response = self.client.post(
            "/api/v1/stock-takes",
            {"title": "Quarterly Count", "notes": "Front shelf count"},
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        session_id = create_response.data["id"]

        line_response = self.client.post(
            f"/api/v1/stock-takes/{session_id}/lines",
            {
                "product_id": str(self.product.id),
                "counted_qty": "7",
                "notes": "Counted on shelf",
            },
            format="json",
        )
        self.assertEqual(line_response.status_code, status.HTTP_200_OK)
        self.assertEqual(line_response.data["counted_line_count"], 1)
        self.assertEqual(line_response.data["total_variance_qty"], "-3.00")

        submit_response = self.client.post(f"/api/v1/stock-takes/{session_id}/submit", {}, format="json")
        self.assertEqual(submit_response.status_code, status.HTTP_200_OK)
        self.assertEqual(submit_response.data["status"], "pending_review")

        complete_response = self.client.post(
            f"/api/v1/stock-takes/{session_id}/complete",
            {},
            format="json",
        )
        self.assertEqual(complete_response.status_code, status.HTTP_200_OK)
        self.assertEqual(complete_response.data["status"], "completed")

        balance = InventoryBalance.objects.get(product=self.product)
        self.assertEqual(balance.quantity_on_hand, Decimal("7"))

    def test_complete_stock_take_rejects_changed_stock(self):
        create_response = self.client.post(
            "/api/v1/stock-takes",
            {"title": "Change Detection", "notes": ""},
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        session_id = create_response.data["id"]

        self.client.post(
            f"/api/v1/stock-takes/{session_id}/lines",
            {
                "product_id": str(self.product.id),
                "counted_qty": "8",
                "notes": "Manual count",
            },
            format="json",
        )

        InventoryBalance.objects.filter(product=self.product).update(quantity_on_hand=Decimal("12"))

        self.client.post(f"/api/v1/stock-takes/{session_id}/submit", {}, format="json")

        complete_response = self.client.post(
            f"/api/v1/stock-takes/{session_id}/complete",
            {},
            format="json",
        )
        self.assertEqual(complete_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("changed during the count", complete_response.data["detail"])


class PurchaseOrderAPITests(APITestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            email="po-manager@example.com",
            username="po-manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.supplier = Supplier.objects.create(name="Main Supplier")
        self.product = Product.objects.create(
            sku="PO-ITEM-1",
            name="Purchase Order Item",
            unit="pcs",
            selling_price=Decimal("30.00"),
        )
        balance = InventoryBalance.objects.get(product=self.product)
        balance.quantity_on_hand = Decimal("2")
        balance.save()
        self.client.force_authenticate(self.manager)

    def test_purchase_order_submit_and_receive_updates_stock(self):
        create_response = self.client.post(
            "/api/v1/purchase-orders",
            {
                "supplier_id": str(self.supplier.id),
                "expected_at": str(timezone.localdate()),
                "notes": "Weekly replenishment",
                "lines": [
                    {
                        "product_id": str(self.product.id),
                        "qty_ordered": "5",
                        "unit_cost": "12.50",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        order_id = create_response.data["id"]
        line_id = create_response.data["lines"][0]["id"]

        submit_response = self.client.post(f"/api/v1/purchase-orders/{order_id}/submit", {}, format="json")
        self.assertEqual(submit_response.status_code, status.HTTP_200_OK)
        self.assertEqual(submit_response.data["status"], PurchaseOrderStatus.ORDERED)

        receive_response = self.client.post(
            f"/api/v1/purchase-orders/{order_id}/receive",
            {
                "idempotency_key": "existing-test-receipt-1",
                "lines": [{"line_id": line_id, "qty_received": "5", "unit_cost": "13.00"}],
            },
            format="json",
        )
        self.assertEqual(receive_response.status_code, status.HTTP_200_OK)
        self.assertEqual(receive_response.data["status"], PurchaseOrderStatus.RECEIVED)

        balance = InventoryBalance.objects.get(product=self.product)
        self.assertEqual(balance.quantity_on_hand, Decimal("7"))

    def test_purchase_order_rejects_over_receiving(self):
        create_response = self.client.post(
            "/api/v1/purchase-orders",
            {
                "supplier_id": str(self.supplier.id),
                "expected_at": str(timezone.localdate()),
                "lines": [
                    {
                        "product_id": str(self.product.id),
                        "qty_ordered": "2",
                        "unit_cost": "10.00",
                    }
                ],
            },
            format="json",
        )
        order_id = create_response.data["id"]
        line_id = create_response.data["lines"][0]["id"]
        self.client.post(f"/api/v1/purchase-orders/{order_id}/submit", {}, format="json")

        response = self.client.post(
            f"/api/v1/purchase-orders/{order_id}/receive",
            {
                "idempotency_key": "existing-test-receipt-2",
                "lines": [{"line_id": line_id, "qty_received": "3"}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
