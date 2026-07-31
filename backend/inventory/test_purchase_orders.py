from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.utils import timezone
from rest_framework import exceptions, status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from catalog.models import Product, Supplier
from inventory.models import (
    AuditEvent,
    InventoryBalance,
    PurchaseOrder,
    PurchaseOrderReceipt,
    PurchaseOrderStatus,
    StockTransaction,
    StockTransactionType,
)
from inventory.services import apply_stock_movement as real_apply_stock_movement


class PurchaseOrderReliabilityTests(APITestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            email="po-reliability-manager@example.com",
            username="po-reliability-manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.cashier = User.objects.create_user(
            email="po-reliability-cashier@example.com",
            username="po-reliability-cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.supplier = Supplier.objects.create(name="Active Supplier")
        self.product = Product.objects.create(
            sku="PO-RELIABLE-1",
            name="Reliable Product",
            unit="pcs",
            selling_price=Decimal("20.00"),
        )
        self.second_product = Product.objects.create(
            sku="PO-RELIABLE-2",
            name="Second Reliable Product",
            unit="pcs",
            selling_price=Decimal("30.00"),
        )
        self.client.force_authenticate(self.manager)

    def valid_payload(self, **overrides):
        payload = {
            "supplier_id": str(self.supplier.id),
            "expected_at": str(timezone.localdate() + timedelta(days=1)),
            "notes": "",
            "lines": [
                {
                    "product_id": str(self.product.id),
                    "qty_ordered": "5",
                    "unit_cost": "12.50",
                }
            ],
        }
        payload.update(overrides)
        return payload

    def create_order(self, **overrides):
        response = self.client.post(
            "/api/v1/purchase-orders",
            self.valid_payload(**overrides),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response

    def submit_order(self, order_id):
        response = self.client.post(
            f"/api/v1/purchase-orders/{order_id}/submit",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response

    def receive(self, order_id, line_id, qty, key, unit_cost="12.50"):
        return self.client.post(
            f"/api/v1/purchase-orders/{order_id}/receive",
            {
                "idempotency_key": key,
                "lines": [
                    {
                        "line_id": line_id,
                        "qty_received": qty,
                        "unit_cost": unit_cost,
                    }
                ],
            },
            format="json",
        )

    def test_missing_or_inactive_supplier_is_rejected(self):
        missing = self.valid_payload()
        missing.pop("supplier_id")
        missing_response = self.client.post(
            "/api/v1/purchase-orders",
            missing,
            format="json",
        )

        self.supplier.is_active = False
        self.supplier.save(update_fields=["is_active", "updated_at"])
        inactive_response = self.client.post(
            "/api/v1/purchase-orders",
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(missing_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Select a supplier", str(missing_response.data))
        self.assertEqual(inactive_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active supplier", str(inactive_response.data))

    def test_missing_or_past_expected_date_is_rejected(self):
        missing = self.valid_payload()
        missing.pop("expected_at")
        missing_response = self.client.post(
            "/api/v1/purchase-orders",
            missing,
            format="json",
        )
        past_response = self.client.post(
            "/api/v1/purchase-orders",
            self.valid_payload(
                expected_at=str(timezone.localdate() - timedelta(days=1))
            ),
            format="json",
        )

        self.assertEqual(missing_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expected delivery date", str(missing_response.data))
        self.assertEqual(past_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("before the order date", str(past_response.data))

    def test_missing_or_inactive_product_is_rejected(self):
        missing_product = self.valid_payload()
        missing_product["lines"][0].pop("product_id")
        missing_response = self.client.post(
            "/api/v1/purchase-orders",
            missing_product,
            format="json",
        )

        self.product.is_active = False
        self.product.save(update_fields=["is_active", "updated_at"])
        inactive_response = self.client.post(
            "/api/v1/purchase-orders",
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(missing_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Select a product", str(missing_response.data))
        self.assertEqual(inactive_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active product", str(inactive_response.data))

    def test_invalid_quantities_are_rejected(self):
        for index, quantity in enumerate(("0", "-1", "1.5", "", "NaN", "Infinity")):
            with self.subTest(quantity=quantity):
                payload = self.valid_payload()
                payload["lines"][0]["qty_ordered"] = quantity
                payload["lines"][0]["product_id"] = (
                    str(self.product.id)
                    if index == 0
                    else str(self.second_product.id)
                )
                response = self.client.post(
                    "/api/v1/purchase-orders",
                    payload,
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_unit_costs_are_rejected(self):
        for unit_cost in ("0", "-1", "", "1.234"):
            with self.subTest(unit_cost=unit_cost):
                payload = self.valid_payload()
                payload["lines"][0]["unit_cost"] = unit_cost
                response = self.client.post(
                    "/api/v1/purchase-orders",
                    payload,
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_duplicate_product_and_empty_order_are_rejected(self):
        duplicate_line = {
            "product_id": str(self.product.id),
            "qty_ordered": "2",
            "unit_cost": "10.00",
        }
        duplicate_response = self.client.post(
            "/api/v1/purchase-orders",
            self.valid_payload(lines=[self.valid_payload()["lines"][0], duplicate_line]),
            format="json",
        )
        empty_response = self.client.post(
            "/api/v1/purchase-orders",
            self.valid_payload(lines=[]),
            format="json",
        )

        self.assertEqual(duplicate_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("same product", str(duplicate_response.data))
        self.assertEqual(empty_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("at least one product", str(empty_response.data))

    def test_backend_calculates_item_and_order_totals(self):
        response = self.create_order(
            lines=[
                {
                    "product_id": str(self.product.id),
                    "qty_ordered": "10",
                    "unit_cost": "800.00",
                },
                {
                    "product_id": str(self.second_product.id),
                    "qty_ordered": "2",
                    "unit_cost": "25.25",
                },
            ]
        )

        self.assertEqual(response.data["lines"][0]["item_total"], "8000.00")
        self.assertEqual(response.data["lines"][1]["item_total"], "50.50")
        self.assertEqual(response.data["order_total"], "8050.50")
        self.assertEqual(response.data["total_quantity_ordered"], "12.00")

    def test_draft_order_can_update_all_fields_and_recalculate_totals(self):
        created = self.create_order()
        replacement_supplier = Supplier.objects.create(name="Replacement Supplier")
        expected_at = timezone.localdate() + timedelta(days=3)
        payload = {
            "supplier_id": str(replacement_supplier.id),
            "expected_at": str(expected_at),
            "notes": "Updated delivery instructions",
            "lines": [
                {
                    "product_id": str(self.product.id),
                    "qty_ordered": "3",
                    "unit_cost": "10.25",
                },
                {
                    "product_id": str(self.second_product.id),
                    "qty_ordered": "2",
                    "unit_cost": "5.50",
                },
            ],
        }

        response = self.client.put(
            f"/api/v1/purchase-orders/{created.data['id']}",
            payload,
            format="json",
        )
        refreshed = self.client.get(
            f"/api/v1/purchase-orders/{created.data['id']}"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["supplier_name"], "Replacement Supplier")
        self.assertEqual(response.data["expected_at"], str(expected_at))
        self.assertEqual(response.data["notes"], "Updated delivery instructions")
        self.assertEqual(response.data["order_total"], "41.75")
        self.assertEqual(response.data["total_quantity_ordered"], "5.00")
        self.assertEqual(len(response.data["lines"]), 2)
        self.assertEqual(refreshed.data["order_total"], "41.75")
        self.assertTrue(
            AuditEvent.objects.filter(
                entity_id=created.data["id"],
                event_type="purchase_order_updated",
            ).exists()
        )

    def test_draft_update_reuses_validation_and_rolls_back_on_error(self):
        created = self.create_order()
        invalid = self.valid_payload(
            lines=[
                self.valid_payload()["lines"][0],
                self.valid_payload()["lines"][0],
            ]
        )

        response = self.client.put(
            f"/api/v1/purchase-orders/{created.data['id']}",
            invalid,
            format="json",
        )
        refreshed = self.client.get(
            f"/api/v1/purchase-orders/{created.data['id']}"
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cannot appear twice", str(response.data))
        self.assertEqual(len(refreshed.data["lines"]), 1)
        self.assertEqual(refreshed.data["order_total"], "62.50")

    def test_non_draft_orders_cannot_be_updated(self):
        for order_status in (
            PurchaseOrderStatus.ORDERED,
            PurchaseOrderStatus.PARTIALLY_RECEIVED,
            PurchaseOrderStatus.RECEIVED,
            PurchaseOrderStatus.CANCELLED,
        ):
            with self.subTest(status=order_status):
                created = self.create_order()
                PurchaseOrder.objects.filter(id=created.data["id"]).update(
                    status=order_status
                )
                response = self.client.put(
                    f"/api/v1/purchase-orders/{created.data['id']}",
                    self.valid_payload(notes="Should not save"),
                    format="json",
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_400_BAD_REQUEST,
                )
                self.assertIn("Only draft", str(response.data))

    def test_new_order_number_is_readable_and_existing_numbers_are_untouched(self):
        existing = PurchaseOrder.objects.create(
            order_no="LEGACY-PO-ABC",
            supplier=self.supplier,
            expected_at=timezone.localdate(),
            created_by=self.manager,
        )
        created = self.create_order()

        self.assertRegex(created.data["order_no"], r"^PO-\d{4}-\d{4,}$")
        existing.refresh_from_db()
        self.assertEqual(existing.order_no, "LEGACY-PO-ABC")

    def test_existing_purchase_order_can_be_opened(self):
        created = self.create_order()

        response = self.client.get(f"/api/v1/purchase-orders/{created.data['id']}")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], created.data["id"])
        self.assertEqual(response.data["lines"][0]["unit_cost"], "12.50")

    def test_removing_draft_item_persists_after_refresh(self):
        created = self.create_order(
            lines=[
                self.valid_payload()["lines"][0],
                {
                    "product_id": str(self.second_product.id),
                    "qty_ordered": "2",
                    "unit_cost": "10.00",
                },
            ]
        )
        order_id = created.data["id"]
        removed_line_id = created.data["lines"][0]["id"]

        delete_response = self.client.delete(
            f"/api/v1/purchase-orders/{order_id}/lines/{removed_line_id}"
        )
        refresh_response = self.client.get(f"/api/v1/purchase-orders/{order_id}")

        self.assertEqual(delete_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(delete_response.data["lines"]), 1)
        self.assertEqual(refresh_response.status_code, status.HTTP_200_OK)
        self.assertNotIn(
            removed_line_id,
            [line["id"] for line in refresh_response.data["lines"]],
        )

    def test_last_removed_item_blocks_submission(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.client.delete(f"/api/v1/purchase-orders/{order_id}/lines/{line_id}")

        response = self.client.post(
            f"/api/v1/purchase-orders/{order_id}/submit",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("at least one product", response.data["detail"])

    def test_draft_can_be_deleted_but_ordered_and_received_cannot(self):
        draft = self.create_order()
        draft_delete = self.client.delete(
            f"/api/v1/purchase-orders/{draft.data['id']}"
        )
        self.assertEqual(draft_delete.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(PurchaseOrder.objects.filter(id=draft.data["id"]).exists())

        ordered = self.create_order()
        self.submit_order(ordered.data["id"])
        ordered_delete = self.client.delete(
            f"/api/v1/purchase-orders/{ordered.data['id']}"
        )
        self.assertEqual(ordered_delete.status_code, status.HTTP_400_BAD_REQUEST)

        line_id = ordered.data["lines"][0]["id"]
        received = self.receive(
            ordered.data["id"],
            line_id,
            "5",
            "received-delete-test",
        )
        self.assertEqual(received.status_code, status.HTTP_200_OK)
        received_delete = self.client.delete(
            f"/api/v1/purchase-orders/{ordered.data['id']}"
        )
        self.assertEqual(received_delete.status_code, status.HTTP_400_BAD_REQUEST)

    def test_ordered_cancellation_requires_reason_and_keeps_history(self):
        created = self.create_order()
        order_id = created.data["id"]
        self.submit_order(order_id)

        missing_reason = self.client.post(
            f"/api/v1/purchase-orders/{order_id}/cancel",
            {"reason": ""},
            format="json",
        )
        self.assertEqual(missing_reason.status_code, status.HTTP_400_BAD_REQUEST)

        cancelled = self.client.post(
            f"/api/v1/purchase-orders/{order_id}/cancel",
            {"reason": "Supplier cannot fulfil the order."},
            format="json",
        )
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        self.assertEqual(cancelled.data["status"], PurchaseOrderStatus.CANCELLED)
        self.assertEqual(str(cancelled.data["cancelled_by"]), str(self.manager.id))
        self.assertIsNotNone(cancelled.data["cancelled_at"])
        self.assertEqual(
            cancelled.data["cancellation_reason"],
            "Supplier cannot fulfil the order.",
        )
        self.assertTrue(PurchaseOrder.objects.filter(id=order_id).exists())
        self.assertTrue(
            AuditEvent.objects.filter(
                entity_id=order_id,
                event_type="purchase_order_cancelled",
                actor=self.manager,
            ).exists()
        )

        active_list = self.client.get("/api/v1/purchase-orders")
        cancelled_list = self.client.get(
            "/api/v1/purchase-orders",
            {"status": "cancelled"},
        )
        self.assertNotIn(order_id, [row["id"] for row in active_list.data["results"]])
        self.assertIn(order_id, [row["id"] for row in cancelled_list.data["results"]])

    def test_cancelled_order_is_blocked_from_receiving(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)
        self.client.post(
            f"/api/v1/purchase-orders/{order_id}/cancel",
            {"reason": "Cancelled before delivery."},
            format="json",
        )

        response = self.receive(order_id, line_id, "1", "cancelled-receipt")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("0"),
        )

    def test_partial_receiving_and_over_receiving(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)

        partial = self.receive(order_id, line_id, "2", "partial-receipt")
        self.assertEqual(partial.status_code, status.HTTP_200_OK)
        self.assertEqual(
            partial.data["status"],
            PurchaseOrderStatus.PARTIALLY_RECEIVED,
        )
        over = self.receive(order_id, line_id, "4", "over-receipt")
        self.assertEqual(over.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("2"),
        )

    def test_complete_receipt_keeps_ordered_cost_and_exposes_actual_cost(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)

        response = self.receive(
            order_id,
            line_id,
            "5",
            "complete-cost-receipt",
            unit_cost="13.00",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], PurchaseOrderStatus.RECEIVED)
        line = response.data["lines"][0]
        self.assertEqual(line["qty_received"], "5.00")
        self.assertEqual(line["unit_cost"], "12.50")
        self.assertEqual(line["ordered_unit_cost"], "12.50")
        self.assertEqual(line["item_total"], "62.50")
        self.assertEqual(line["ordered_total"], "62.50")
        self.assertEqual(response.data["order_total"], "62.50")
        self.assertEqual(response.data["ordered_total"], "62.50")
        self.assertEqual(response.data["actual_received_total"], "65.00")
        self.assertEqual(len(response.data["receipt_history"]), 1)
        receipt = response.data["receipt_history"][0]
        self.assertEqual(receipt["product_sku"], self.product.sku)
        self.assertEqual(receipt["quantity_received"], "5.00")
        self.assertEqual(receipt["actual_unit_cost"], "13.00")
        self.assertEqual(receipt["actual_total"], "65.00")
        self.assertEqual(receipt["received_by_email"], self.manager.email)
        self.assertEqual(receipt["purchase_order_id"], order_id)
        self.assertEqual(
            receipt["purchase_order_reference"],
            response.data["order_no"],
        )
        self.assertTrue(receipt["received_at"])

        self.product.refresh_from_db()
        self.assertEqual(self.product.avg_cost, Decimal("13.00"))
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("5"),
        )

    def test_two_partial_receipts_at_same_cost_remain_separate(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)

        first = self.receive(
            order_id,
            line_id,
            "2",
            "same-cost-receipt-1",
        )
        second = self.receive(
            order_id,
            line_id,
            "3",
            "same-cost-receipt-2",
        )

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["lines"][0]["qty_received"], "5.00")
        self.assertEqual(second.data["lines"][0]["unit_cost"], "12.50")
        self.assertEqual(len(second.data["receipt_history"]), 2)
        self.assertEqual(
            [row["quantity_received"] for row in second.data["receipt_history"]],
            ["2.00", "3.00"],
        )
        self.assertEqual(
            [row["actual_unit_cost"] for row in second.data["receipt_history"]],
            ["12.50", "12.50"],
        )
        self.assertEqual(second.data["actual_received_total"], "62.50")
        self.assertEqual(
            StockTransaction.objects.filter(
                reference_id=order_id,
                product=self.product,
                type=StockTransactionType.PURCHASE,
            ).count(),
            2,
        )
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("5"),
        )

    def test_partial_receipts_at_different_costs_preserve_order_and_average(self):
        created = self.create_order(
            lines=[
                {
                    "product_id": str(self.product.id),
                    "qty_ordered": "10",
                    "unit_cost": "700.00",
                }
            ]
        )
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)

        first = self.receive(
            order_id,
            line_id,
            "6",
            "different-cost-receipt-1",
            unit_cost="700.00",
        )
        second = self.receive(
            order_id,
            line_id,
            "4",
            "different-cost-receipt-2",
            unit_cost="720.00",
        )

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(
            first.data["status"],
            PurchaseOrderStatus.PARTIALLY_RECEIVED,
        )
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["status"], PurchaseOrderStatus.RECEIVED)
        line = second.data["lines"][0]
        self.assertEqual(line["qty_received"], "10.00")
        self.assertEqual(Decimal(str(line["remaining_qty"])), Decimal("0"))
        self.assertEqual(line["unit_cost"], "700.00")
        self.assertEqual(line["ordered_unit_cost"], "700.00")
        self.assertEqual(line["ordered_total"], "7000.00")
        self.assertEqual(second.data["ordered_total"], "7000.00")
        self.assertEqual(second.data["actual_received_total"], "7080.00")
        self.assertEqual(
            [
                (
                    row["quantity_received"],
                    row["actual_unit_cost"],
                    row["actual_total"],
                )
                for row in second.data["receipt_history"]
            ],
            [
                ("6.00", "700.00", "4200.00"),
                ("4.00", "720.00", "2880.00"),
            ],
        )

        self.product.refresh_from_db()
        self.assertEqual(self.product.avg_cost, Decimal("708.00"))
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("10"),
        )

    def test_duplicate_receipt_submission_is_idempotent(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)

        first = self.receive(order_id, line_id, "2", "same-receipt-key")
        second = self.receive(order_id, line_id, "2", "same-receipt-key")

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("2"),
        )
        self.assertEqual(
            StockTransaction.objects.filter(
                product=self.product,
                reference_id=order_id,
            ).count(),
            1,
        )
        self.assertEqual(
            PurchaseOrderReceipt.objects.filter(order_id=order_id).count(),
            1,
        )

    def test_failed_receipt_rolls_back_all_stock_changes(self):
        created = self.create_order(
            lines=[
                self.valid_payload()["lines"][0],
                {
                    "product_id": str(self.second_product.id),
                    "qty_ordered": "3",
                    "unit_cost": "8.00",
                },
            ]
        )
        order_id = created.data["id"]
        self.submit_order(order_id)
        calls = 0

        def fail_second(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise exceptions.ValidationError(
                    {"detail": "Simulated receipt failure."}
                )
            return real_apply_stock_movement(**kwargs)

        with patch(
            "inventory.services.apply_stock_movement",
            side_effect=fail_second,
        ):
            response = self.client.post(
                f"/api/v1/purchase-orders/{order_id}/receive",
                {
                    "idempotency_key": "atomic-receipt",
                    "lines": [
                        {
                            "line_id": created.data["lines"][0]["id"],
                            "qty_received": "1",
                            "unit_cost": "12.50",
                        },
                        {
                            "line_id": created.data["lines"][1]["id"],
                            "qty_received": "1",
                            "unit_cost": "8.00",
                        },
                    ],
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            InventoryBalance.objects.get(product=self.product).quantity_on_hand,
            Decimal("0"),
        )
        self.assertEqual(
            InventoryBalance.objects.get(
                product=self.second_product
            ).quantity_on_hand,
            Decimal("0"),
        )
        self.assertEqual(
            StockTransaction.objects.filter(reference_id=order_id).count(),
            0,
        )
        self.assertFalse(
            PurchaseOrderReceipt.objects.filter(
                order_id=order_id,
                idempotency_key="atomic-receipt",
            ).exists()
        )

    def test_successful_receipt_creates_one_correct_stock_in_record(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)

        response = self.receive(order_id, line_id, "3", "stock-record-receipt")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        transactions = StockTransaction.objects.filter(
            reference_id=order_id,
            product=self.product,
        )
        self.assertEqual(transactions.count(), 1)
        transaction_record = transactions.get()
        self.assertEqual(transaction_record.type, StockTransactionType.PURCHASE)
        self.assertEqual(transaction_record.qty_delta, Decimal("3"))
        self.assertEqual(transaction_record.unit_cost, Decimal("12.50"))

    def test_cashier_cannot_create_cancel_delete_or_receive(self):
        created = self.create_order()
        order_id = created.data["id"]
        line_id = created.data["lines"][0]["id"]
        self.submit_order(order_id)
        self.client.force_authenticate(self.cashier)

        create_response = self.client.post(
            "/api/v1/purchase-orders",
            self.valid_payload(),
            format="json",
        )
        update_response = self.client.put(
            f"/api/v1/purchase-orders/{order_id}",
            self.valid_payload(),
            format="json",
        )
        cancel_response = self.client.post(
            f"/api/v1/purchase-orders/{order_id}/cancel",
            {"reason": "Not allowed"},
            format="json",
        )
        receive_response = self.receive(
            order_id,
            line_id,
            "1",
            "unauthorized-receipt",
        )
        delete_response = self.client.delete(
            f"/api/v1/purchase-orders/{order_id}"
        )

        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(update_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(cancel_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(receive_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(delete_response.status_code, status.HTTP_403_FORBIDDEN)
