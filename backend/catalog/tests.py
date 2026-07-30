from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from decimal import Decimal
from unittest.mock import patch

from django.utils import timezone
from rest_framework import exceptions, status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from inventory.models import (
    InventoryBalance,
    PurchaseOrder,
    PurchaseOrderLine,
    StockTransaction,
)
from inventory.services import create_purchase_order
from pos.models import Sale, SaleItem, SaleStatus
from pos.services import _normalize_sale_items
from .models import Product, Supplier
from .serializers import ProductSerializer
from .sku import normalize_sku, suggest_sku


class CatalogPermissionTests(APITestCase):
    def setUp(self):
        self.clerk = User.objects.create_user(
            email="clerk@example.com",
            username="clerk",
            password="StrongPass123!",
            role=UserRole.CLERK,
        )
        self.manager = User.objects.create_user(
            email="manager@example.com",
            username="manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.cashier = User.objects.create_user(
            email="cashier@example.com",
            username="cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.product = Product.objects.create(
            sku="SKU-001",
            name="Demo Product",
            unit="pcs",
            selling_price=Decimal("10.00"),
            avg_cost=Decimal("6.25"),
        )
        self.supplier = Supplier.objects.create(name="Demo Supplier")

    def test_clerk_can_read_but_cannot_write_products(self):
        self.client.force_authenticate(self.clerk)

        list_response = self.client.get("/api/v1/products/")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)

        create_response = self.client.post(
            "/api/v1/products/",
            {
                "sku": "SKU-002",
                "name": "Second Product",
                "unit": "pcs",
                "selling_price": "12.50",
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)

        patch_response = self.client.patch(
            f"/api/v1/products/{self.product.id}/",
            {"name": "Changed Product"},
            format="json",
        )
        self.assertEqual(patch_response.status_code, status.HTTP_403_FORBIDDEN)

        delete_response = self.client.delete(f"/api/v1/products/{self.product.id}/")
        self.assertEqual(delete_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_clerk_can_read_but_cannot_write_suppliers(self):
        self.client.force_authenticate(self.clerk)

        list_response = self.client.get("/api/v1/suppliers/")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)

        create_response = self.client.post(
            "/api/v1/suppliers/",
            {
                "name": "Second Supplier",
                "phone": "123456789",
                "email": "supplier2@example.com",
                "address": "Main Road",
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)

        patch_response = self.client.patch(
            f"/api/v1/suppliers/{self.supplier.id}/",
            {"name": "Changed Supplier"},
            format="json",
        )
        self.assertEqual(patch_response.status_code, status.HTTP_403_FORBIDDEN)

        delete_response = self.client.delete(f"/api/v1/suppliers/{self.supplier.id}/")
        self.assertEqual(delete_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_manager_can_create_catalog_records(self):
        self.client.force_authenticate(self.manager)

        product_response = self.client.post(
            "/api/v1/products/",
            {
                "sku": "SKU-003",
                "name": "Manager Product",
                "unit": "pcs",
                "selling_price": "15.00",
            },
            format="json",
        )
        self.assertEqual(product_response.status_code, status.HTTP_201_CREATED)

        supplier_response = self.client.post(
            "/api/v1/suppliers/",
            {
                "name": "Manager Supplier",
                "phone": "222333444",
                "email": "supplier3@example.com",
                "address": "Warehouse District",
            },
            format="json",
        )
        self.assertEqual(supplier_response.status_code, status.HTTP_201_CREATED)

    def test_manager_can_configure_serial_number_requirement(self):
        self.client.force_authenticate(self.manager)

        create_response = self.client.post(
            "/api/v1/products/",
            {
                "sku": "SER-001",
                "name": "Serialized Product",
                "unit": "pcs",
                "selling_price": "99.00",
                "requires_serial_number": True,
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(create_response.data["requires_serial_number"])

        product_id = create_response.data["id"]
        patch_response = self.client.patch(
            f"/api/v1/products/{product_id}/",
            {"requires_serial_number": False},
            format="json",
        )
        self.assertEqual(patch_response.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_response.data["requires_serial_number"])

    def test_cashier_catalog_response_does_not_expose_average_cost(self):
        self.client.force_authenticate(self.cashier)

        response = self.client.get("/api/v1/products/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertNotIn("avg_cost", results[0])

    def test_manager_catalog_response_includes_average_cost(self):
        self.client.force_authenticate(self.manager)

        response = self.client.get("/api/v1/products/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertEqual(results[0]["avg_cost"], "6.25")


class CatalogArchiveTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="archive-admin@example.com",
            username="archive-admin",
            password="StrongPass123!",
            role=UserRole.ADMIN,
        )
        self.product = Product.objects.create(
            sku="ARCHIVE-001",
            name="Historical Product",
            unit="pcs",
            selling_price=Decimal("12.00"),
        )
        self.supplier = Supplier.objects.create(name="Historical Supplier")
        self.sale = Sale.objects.create(
            receipt_no="R-ARCHIVE-001",
            cashier=self.admin,
            status=SaleStatus.PAID,
            subtotal=Decimal("12.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("12.00"),
            paid_total=Decimal("12.00"),
        )
        self.sale_item = SaleItem.objects.create(
            sale=self.sale,
            product=self.product,
            qty=Decimal("1"),
            unit_price=Decimal("12.00"),
            line_total=Decimal("12.00"),
        )
        self.order = PurchaseOrder.objects.create(
            order_no="PO-ARCHIVE-001",
            supplier=self.supplier,
            expected_at=timezone.localdate() + timedelta(days=1),
            created_by=self.admin,
        )
        self.order_line = PurchaseOrderLine.objects.create(
            order=self.order,
            product=self.product,
            qty_ordered=Decimal("2"),
            unit_cost=Decimal("5.00"),
        )
        self.client.force_authenticate(self.admin)

    def _result_ids(self, response):
        records = response.data.get("results", response.data)
        return {str(record["id"]) for record in records}

    def test_product_with_history_is_archived_idempotently_without_losing_history(self):
        url = f"/api/v1/products/{self.product.id}/"

        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["detail"], "Product archived successfully.")

        self.product.refresh_from_db()
        self.assertFalse(self.product.is_active)
        self.assertTrue(SaleItem.objects.filter(id=self.sale_item.id).exists())
        self.assertTrue(
            PurchaseOrderLine.objects.filter(id=self.order_line.id).exists()
        )

        repeated = self.client.delete(url)
        self.assertEqual(repeated.status_code, status.HTTP_200_OK)
        self.assertEqual(
            repeated.data["detail"],
            "Product archived successfully.",
        )
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_active)

        normal_list = self.client.get("/api/v1/products/")
        self.assertNotIn(str(self.product.id), self._result_ids(normal_list))
        historical_list = self.client.get(
            "/api/v1/products/",
            {"include_inactive": "true"},
        )
        self.assertIn(str(self.product.id), self._result_ids(historical_list))

        report = self.client.get(
            "/api/v1/reports/sales",
            {
                "output": "csv",
                "product_id": str(self.product.id),
            },
        )
        self.assertEqual(report.status_code, status.HTTP_200_OK)
        self.assertIn(self.product.sku, report.content.decode("utf-8"))

    def test_archived_product_cannot_be_used_for_new_sale_or_purchase_order(self):
        self.client.delete(f"/api/v1/products/{self.product.id}/")
        self.product.refresh_from_db()

        with self.assertRaises(exceptions.ValidationError):
            _normalize_sale_items(
                [{"product_id": self.product.id, "qty": Decimal("1")}]
            )
        with self.assertRaises(exceptions.ValidationError):
            create_purchase_order(
                supplier=self.supplier,
                lines_data=[
                    {
                        "product": self.product,
                        "qty_ordered": Decimal("1"),
                        "unit_cost": Decimal("5.00"),
                    }
                ],
                created_by=self.admin,
                expected_at=timezone.localdate() + timedelta(days=2),
            )

    def test_supplier_with_purchase_order_is_archived_idempotently_and_history_remains(self):
        url = f"/api/v1/suppliers/{self.supplier.id}/"

        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["detail"],
            "Supplier archived successfully.",
        )
        self.supplier.refresh_from_db()
        self.assertFalse(self.supplier.is_active)

        repeated = self.client.delete(url)
        self.assertEqual(repeated.status_code, status.HTTP_200_OK)
        self.supplier.refresh_from_db()
        self.assertFalse(self.supplier.is_active)

        normal_list = self.client.get("/api/v1/suppliers/")
        self.assertNotIn(str(self.supplier.id), self._result_ids(normal_list))

        order_response = self.client.get(
            f"/api/v1/purchase-orders/{self.order.id}"
        )
        self.assertEqual(order_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            order_response.data["supplier_name"],
            self.supplier.name,
        )

        with self.assertRaises(exceptions.ValidationError):
            create_purchase_order(
                supplier=self.supplier,
                lines_data=[
                    {
                        "product": self.product,
                        "qty_ordered": Decimal("1"),
                        "unit_cost": Decimal("5.00"),
                    }
                ],
                created_by=self.admin,
                expected_at=timezone.localdate() + timedelta(days=2),
            )


class ProductSKUAndValidationTests(APITestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            email="product-manager@example.com",
            username="product-manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.client.force_authenticate(self.manager)

    def test_sku_suggestion_is_readable_and_deterministic(self):
        name = "iPhone 16 Pro 128GB Black"
        self.assertEqual(suggest_sku(name), "IP16P-128-BLK")
        self.assertEqual(suggest_sku(name), suggest_sku(name))

    def test_sku_normalization_uses_uppercase_single_hyphens(self):
        self.assertEqual(normalize_sku("  ip 16__pro / black  "), "IP-16-PRO-BLACK")

    def test_manual_create_normalizes_sku_and_defaults_unit_to_pcs(self):
        response = self.client.post(
            "/api/v1/products/",
            {
                "sku": " phone  16_black ",
                "name": "Phone 16 Black",
                "category": "Phones",
                "selling_price": "900.00",
                "reorder_level": "5",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        product = Product.objects.get(pk=response.data["id"])
        self.assertEqual(product.sku, "PHONE-16-BLACK")
        self.assertEqual(product.unit, "pcs")
        self.assertEqual(product.inventory_balance.quantity_on_hand, Decimal("0"))

    def test_duplicate_sku_is_rejected_case_insensitively(self):
        Product.objects.create(
            sku="PHONE-16",
            name="Phone 16",
            category="Phones",
            selling_price=Decimal("900.00"),
        )

        response = self.client.post(
            "/api/v1/products/",
            {
                "sku": "phone-16",
                "name": "Different Phone",
                "category": "Phones",
                "selling_price": "800.00",
                "reorder_level": "0",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already exists", str(response.data).lower())

    def test_updating_other_fields_preserves_existing_legacy_sku(self):
        product = Product.objects.create(
            sku="legacy sku",
            name="Legacy Product",
            selling_price=Decimal("10.00"),
        )

        response = self.client.patch(
            f"/api/v1/products/{product.id}/",
            {"name": "Updated Legacy Product"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        product.refresh_from_db()
        self.assertEqual(product.sku, "legacy sku")

    def test_manual_product_validation_rejects_invalid_values(self):
        negative_price = self.client.post(
            "/api/v1/products/",
            {
                "sku": "BAD-PRICE",
                "name": "Bad Price",
                "selling_price": "-1",
                "reorder_level": "0",
            },
            format="json",
        )
        decimal_alert = self.client.post(
            "/api/v1/products/",
            {
                "sku": "BAD-ALERT",
                "name": "Bad Alert",
                "selling_price": "1",
                "reorder_level": "1.5",
            },
            format="json",
        )

        self.assertEqual(negative_price.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(decimal_alert.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("whole number", str(decimal_alert.data))

    def test_suggestion_endpoint_reports_conflict_without_suffix(self):
        Product.objects.create(
            sku="IP16P-128-BLK",
            name="Existing Variant",
            selling_price=Decimal("1.00"),
        )

        response = self.client.post(
            "/api/v1/products/suggest-sku",
            {"name": "iPhone 16 Pro 128GB Black"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["sku"], "IP16P-128-BLK")
        self.assertFalse(response.data["available"])


class ProductCSVImportTests(APITestCase):
    url = "/api/v1/import/products-csv"

    def setUp(self):
        self.manager = User.objects.create_user(
            email="csv-manager@example.com",
            username="csv-manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.clerk = User.objects.create_user(
            email="csv-clerk@example.com",
            username="csv-clerk",
            password="StrongPass123!",
            role=UserRole.CLERK,
        )
        self.client.force_authenticate(self.manager)

    def preview(self, content: str | bytes, filename="products.csv"):
        payload = content if isinstance(content, bytes) else content.encode("utf-8")
        upload = SimpleUploadedFile(filename, payload, content_type="text/csv")
        return self.client.post(self.url, {"file": upload, "mode": "preview"}, format="multipart")

    def commit(self, rows):
        return self.client.post(
            self.url,
            {"mode": "commit", "rows": rows},
            format="json",
        )

    def test_valid_preview_supports_bom_quoted_commas_and_empty_rows(self):
        response = self.preview(
            b"\xef\xbb\xbfproduct_name,sku,category,selling_price,low_stock_alert\r\n"
            b'"Mouse, Wireless",,Accessories,25.50,3\r\n\r\n'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["has_errors"])
        self.assertEqual(len(response.data["rows"]), 1)
        self.assertEqual(response.data["rows"][0]["product_name"], "Mouse, Wireless")
        self.assertTrue(response.data["rows"][0]["sku_generated"])

    def test_blank_optional_values_generate_sku_and_use_safe_defaults(self):
        response = self.preview(
            "product_name,sku,category,selling_price,low_stock_alert\n"
            "iPhone 16 Pro 128GB Black,,Phones,1199.00,\n"
        )

        row = response.data["rows"][0]
        self.assertEqual(row["sku"], "IP16P-128-BLK")
        self.assertEqual(row["low_stock_alert"], "0")

    def test_valid_import_creates_zero_stock_products_without_movements(self):
        preview = self.preview(
            "product_name,sku,category,selling_price,low_stock_alert\n"
            "Keyboard,KEY-001,Accessories,30.00,4\n"
            "Monitor,MON-001,Displays,250.00,2\n"
        )
        response = self.commit(preview.data["rows"])

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["imported"], 2)
        self.assertEqual(
            response.data["detail"],
            "2 products imported successfully. Current stock: 0.",
        )
        imported = Product.objects.filter(sku__in=["KEY-001", "MON-001"])
        self.assertEqual(imported.count(), 2)
        self.assertTrue(all(product.unit == "pcs" for product in imported))
        self.assertTrue(
            all(
                balance.quantity_on_hand == Decimal("0")
                for balance in InventoryBalance.objects.filter(product__in=imported)
            )
        )
        self.assertEqual(StockTransaction.objects.filter(product__in=imported).count(), 0)

    def test_duplicate_sku_inside_csv_is_blocking(self):
        response = self.preview(
            "product_name,sku,category,selling_price\n"
            "Keyboard,DUP-001,Accessories,30\n"
            "Mouse,dup-001,Accessories,20\n"
        )

        self.assertTrue(response.data["has_errors"])
        self.assertTrue(
            all("appears more than once" in " ".join(row["errors"]) for row in response.data["rows"])
        )

    def test_duplicate_database_sku_is_blocking_case_insensitively(self):
        Product.objects.create(
            sku="EXIST-001",
            name="Existing",
            selling_price=Decimal("1.00"),
        )
        response = self.preview(
            "product_name,sku,category,selling_price\n"
            "New Product,exist-001,Category,10\n"
        )

        self.assertTrue(response.data["has_errors"])
        self.assertIn("already exists", " ".join(response.data["rows"][0]["errors"]))

    def test_invalid_prices_and_low_stock_alerts_are_blocking(self):
        response = self.preview(
            "product_name,sku,category,selling_price,low_stock_alert\n"
            "Negative,NEG-001,Category,-1,0\n"
            "Text Price,TXT-001,Category,abc,0\n"
            "Decimal Alert,ALT-001,Category,10,1.5\n"
        )

        self.assertTrue(response.data["has_errors"])
        self.assertIn("zero or greater", " ".join(response.data["rows"][0]["errors"]))
        self.assertIn("valid number", " ".join(response.data["rows"][1]["errors"]))
        self.assertIn("whole number", " ".join(response.data["rows"][2]["errors"]))

    def test_missing_headers_and_malformed_csv_are_rejected(self):
        missing = self.preview("product_name,sku\nMouse,MOU-001\n")
        malformed = self.preview(
            'product_name,sku,category,selling_price\n"Unclosed,MOU-001,Accessories,20\n'
        )

        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("missing required columns", missing.data["detail"])
        self.assertEqual(malformed.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("malformed", malformed.data["detail"])

    def test_supplied_sku_is_normalized_to_uppercase_hyphens(self):
        response = self.preview(
            "product_name,sku,category,selling_price\n"
            "Mouse,mouse 001,Accessories,20\n"
        )

        self.assertFalse(response.data["has_errors"])
        self.assertEqual(response.data["rows"][0]["sku"], "MOUSE-001")

    def test_non_csv_empty_and_oversized_files_are_rejected(self):
        not_csv = self.preview(
            "product_name,category,selling_price\nMouse,Accessories,20\n",
            filename="products.txt",
        )
        empty = self.preview(b"")
        oversized = self.preview(b"x" * (2 * 1024 * 1024 + 1))

        self.assertEqual(not_csv.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(not_csv.data["detail"], "Choose a CSV file.")
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(empty.data["detail"], "CSV file is empty.")
        self.assertEqual(oversized.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("2 MB or smaller", oversized.data["detail"])

    def test_repeated_commit_does_not_create_duplicates(self):
        preview = self.preview(
            "product_name,sku,category,selling_price\n"
            "Mouse,ONCE-001,Accessories,20\n"
        )

        first = self.commit(preview.data["rows"])
        second = self.commit(preview.data["rows"])

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Product.objects.filter(sku="ONCE-001").count(), 1)

    def test_possible_duplicate_name_is_a_non_blocking_warning(self):
        Product.objects.create(
            sku="OLD-001",
            name="Wireless Mouse",
            selling_price=Decimal("20.00"),
        )
        response = self.preview(
            "product_name,sku,category,selling_price\n"
            "  wireless   mouse  ,NEW-001,Accessories,25\n"
        )

        self.assertFalse(response.data["has_errors"])
        self.assertEqual(response.data["rows"][0]["status"], "warning")

    def test_unauthorized_user_cannot_preview_or_import(self):
        self.client.force_authenticate(self.clerk)
        preview = self.preview(
            "product_name,sku,category,selling_price\nMouse,MOU-001,Accessories,20\n"
        )
        commit = self.commit(
            [
                {
                    "row_number": 2,
                    "product_name": "Mouse",
                    "sku": "MOU-001",
                    "sku_generated": False,
                    "category": "Accessories",
                    "selling_price": "20.00",
                    "low_stock_alert": "0",
                }
            ]
        )

        self.assertEqual(preview.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(commit.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Product.objects.filter(sku="MOU-001").exists())

    def test_atomic_rollback_when_second_create_fails(self):
        preview = self.preview(
            "product_name,sku,category,selling_price\n"
            "Keyboard,ROLL-001,Accessories,30\n"
            "Mouse,ROLL-002,Accessories,20\n"
        )
        call_count = 0

        def fail_second(serializer, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise RuntimeError("simulated database failure")
            return Product.objects.create(**serializer.validated_data)

        with patch.object(ProductSerializer, "save", new=fail_second):
            response = self.commit(preview.data["rows"])

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Product.objects.filter(sku__startswith="ROLL-").exists())
