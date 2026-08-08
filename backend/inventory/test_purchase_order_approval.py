from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from catalog.models import Product, Supplier
from inventory.models import InventoryBalance, PurchaseOrder, PurchaseOrderStatus


class PurchaseOrderApprovalWorkflowTests(APITestCase):
    def setUp(self):
        self.clerk = User.objects.create_user(email="po-clerk@example.com", username="po-clerk", password="StrongPass123!", role=UserRole.CLERK)
        self.manager = User.objects.create_user(email="po-manager@example.com", username="po-manager", password="StrongPass123!", role=UserRole.MANAGER)
        self.admin = User.objects.create_user(email="po-admin@example.com", username="po-admin", password="StrongPass123!", role=UserRole.ADMIN)
        self.supplier = Supplier.objects.create(name="Hargeisa Electronics")
        self.product = Product.objects.create(sku="FAST-CHARGER", name="Fast Charger", unit="pcs", selling_price=Decimal("10"))
        self.client.force_authenticate(self.clerk)

    def payload(self, **overrides):
        data = {
            "supplier_id": str(self.supplier.id),
            "expected_at": str(timezone.localdate() + timedelta(days=2)),
            "notes": "Urgent replacement stock",
            "lines": [{"product_id": str(self.product.id), "qty_ordered": "20", "unit_cost": "5.00"}],
        }
        data.update(overrides)
        return data

    def create_draft(self):
        response = self.client.post("/api/v1/purchase-orders", self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["status"], PurchaseOrderStatus.DRAFT)
        return response.data

    def submit_for_approval(self, order_id):
        response = self.client.post(f"/api/v1/purchase-orders/{order_id}/submit", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["status"], PurchaseOrderStatus.PENDING_APPROVAL)
        return response.data

    def test_clerk_can_create_and_edit_own_draft(self):
        created = self.create_draft()
        edited = self.client.put(
            f"/api/v1/purchase-orders/{created['id']}",
            self.payload(notes="Corrected expected delivery"),
            format="json",
        )
        self.assertEqual(edited.status_code, status.HTTP_200_OK, edited.data)
        self.assertEqual(edited.data["notes"], "Corrected expected delivery")

    def test_clerk_submission_requires_manager_approval_and_changes_no_stock(self):
        created = self.create_draft()
        submitted = self.submit_for_approval(created["id"])
        self.assertIsNotNone(submitted["submitted_at"])
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("0"))

        # There is no client-controlled status endpoint; submit is the only transition and stays pending for Clerks.
        self.assertEqual(PurchaseOrder.objects.get(id=created["id"]).status, PurchaseOrderStatus.PENDING_APPROVAL)

    def test_clerk_cannot_approve_reject_cancel_or_receive_pending_order(self):
        created = self.create_draft()
        self.submit_for_approval(created["id"])
        order_id = created["id"]
        line_id = created["lines"][0]["id"]
        self.assertEqual(self.client.post(f"/api/v1/purchase-orders/{order_id}/approve", {}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post(f"/api/v1/purchase-orders/{order_id}/reject", {"reason": "No"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post(f"/api/v1/purchase-orders/{order_id}/cancel", {"reason": "No"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        receive = self.client.post(f"/api/v1/purchase-orders/{order_id}/receive", {"idempotency_key": "pending-receipt", "lines": [{"line_id": line_id, "qty_received": "1", "unit_cost": "5"}]}, format="json")
        self.assertEqual(receive.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("0"))

    def test_manager_and_admin_can_approve_and_approval_does_not_change_stock(self):
        created = self.create_draft()
        self.submit_for_approval(created["id"])
        self.client.force_authenticate(self.manager)
        approved = self.client.post(f"/api/v1/purchase-orders/{created['id']}/approve", {}, format="json")
        self.assertEqual(approved.status_code, status.HTTP_200_OK, approved.data)
        self.assertEqual(approved.data["status"], PurchaseOrderStatus.ORDERED)
        self.assertEqual(approved.data["approved_by"], self.manager.id)
        self.assertIsNotNone(approved.data["approved_at"])
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("0"))

        self.client.force_authenticate(self.clerk)
        another = self.create_draft()
        self.submit_for_approval(another["id"])
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(f"/api/v1/purchase-orders/{another['id']}/approve", {}, format="json").status_code, status.HTTP_200_OK)

    def test_manager_rejection_is_visible_to_clerk_and_can_be_returned_to_draft(self):
        created = self.create_draft()
        self.submit_for_approval(created["id"])
        self.client.force_authenticate(self.manager)
        rejected = self.client.post(f"/api/v1/purchase-orders/{created['id']}/reject", {"reason": "Supplier price is too high."}, format="json")
        self.assertEqual(rejected.status_code, status.HTTP_200_OK, rejected.data)
        self.assertEqual(rejected.data["status"], PurchaseOrderStatus.REJECTED)
        self.assertEqual(rejected.data["rejection_reason"], "Supplier price is too high.")
        self.assertIsNotNone(rejected.data["rejected_at"])

        self.client.force_authenticate(self.clerk)
        visible = self.client.get(f"/api/v1/purchase-orders/{created['id']}")
        self.assertEqual(visible.data["rejection_reason"], "Supplier price is too high.")
        returned = self.client.post(f"/api/v1/purchase-orders/{created['id']}/return-to-draft", {}, format="json")
        self.assertEqual(returned.status_code, status.HTTP_200_OK, returned.data)
        self.assertEqual(returned.data["status"], PurchaseOrderStatus.DRAFT)

    def test_clerk_can_partially_and_fully_receive_approved_order_without_duplicates(self):
        created = self.create_draft()
        self.submit_for_approval(created["id"])
        self.client.force_authenticate(self.manager)
        self.client.post(f"/api/v1/purchase-orders/{created['id']}/approve", {}, format="json")
        self.client.force_authenticate(self.clerk)
        line_id = created["lines"][0]["id"]
        first_payload = {"idempotency_key": "partial-12", "lines": [{"line_id": line_id, "qty_received": "12", "unit_cost": "5"}]}
        first = self.client.post(f"/api/v1/purchase-orders/{created['id']}/receive", first_payload, format="json")
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.data)
        self.assertEqual(first.data["status"], PurchaseOrderStatus.PARTIALLY_RECEIVED)
        self.assertEqual(first.data["lines"][0]["remaining_qty"], Decimal("8.00"))
        duplicate = self.client.post(f"/api/v1/purchase-orders/{created['id']}/receive", first_payload, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_200_OK)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("12"))
        final = self.client.post(f"/api/v1/purchase-orders/{created['id']}/receive", {"idempotency_key": "final-8", "lines": [{"line_id": line_id, "qty_received": "8", "unit_cost": "5"}]}, format="json")
        self.assertEqual(final.status_code, status.HTTP_200_OK, final.data)
        self.assertEqual(final.data["status"], PurchaseOrderStatus.RECEIVED)
        self.assertEqual(InventoryBalance.objects.get(product=self.product).quantity_on_hand, Decimal("20"))

    def test_manager_can_cancel_ordered_order_but_clerk_cannot(self):
        created = self.create_draft()
        self.submit_for_approval(created["id"])
        self.client.force_authenticate(self.manager)
        self.client.post(f"/api/v1/purchase-orders/{created['id']}/approve", {}, format="json")
        self.client.force_authenticate(self.clerk)
        forbidden = self.client.post(f"/api/v1/purchase-orders/{created['id']}/cancel", {"reason": "Not allowed"}, format="json")
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.manager)
        cancelled = self.client.post(f"/api/v1/purchase-orders/{created['id']}/cancel", {"reason": "Supplier closed."}, format="json")
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK, cancelled.data)
        self.assertEqual(cancelled.data["status"], PurchaseOrderStatus.CANCELLED)

    def test_approval_queue_is_manager_admin_only_and_updates_after_decision(self):
        created = self.create_draft()
        self.submit_for_approval(created["id"])

        self.client.force_authenticate(self.manager)
        manager_queue = self.client.get("/api/v1/purchase-orders", {"status": "pending_approval", "approval_queue": "1"})
        self.assertEqual(manager_queue.status_code, status.HTTP_200_OK)
        self.assertEqual(manager_queue.data["count"], 1)
        self.assertEqual(manager_queue.data["results"][0]["id"], created["id"])

        self.client.force_authenticate(self.admin)
        admin_queue = self.client.get("/api/v1/purchase-orders", {"status": "pending_approval", "approval_queue": "1"})
        self.assertEqual(admin_queue.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_queue.data["count"], 1)

        self.client.force_authenticate(self.clerk)
        self.assertEqual(self.client.get("/api/v1/purchase-orders", {"status": "pending_approval", "approval_queue": "1"}).status_code, status.HTTP_403_FORBIDDEN)
        cashier = User.objects.create_user(email="po-cashier@example.com", username="po-cashier", password="StrongPass123!", role=UserRole.CASHIER)
        self.client.force_authenticate(cashier)
        self.assertEqual(self.client.get("/api/v1/purchase-orders", {"status": "pending_approval", "approval_queue": "1"}).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.manager)
        self.client.post(f"/api/v1/purchase-orders/{created['id']}/approve", {}, format="json")
        empty_queue = self.client.get("/api/v1/purchase-orders", {"status": "pending_approval", "approval_queue": "1"})
        self.assertEqual(empty_queue.status_code, status.HTTP_200_OK)
        self.assertEqual(empty_queue.data["count"], 0)
