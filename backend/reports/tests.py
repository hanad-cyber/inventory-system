from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from catalog.models import Product
from inventory.models import InventoryBalance, StockTransaction, StockTransactionType
from pos.models import Return, ReturnItem, Sale, SaleItem, SaleStatus


class ReportsTests(APITestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            email="reports-manager@example.com",
            username="reports-manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.product = Product.objects.create(
            sku="SKU-RPT",
            name="Report Product",
            unit="pcs",
            selling_price=Decimal("15.00"),
        )
        balance = InventoryBalance.objects.get(product=self.product)
        balance.quantity_on_hand = Decimal("25")
        balance.save()

        self.recent_sale = Sale.objects.create(
            receipt_no="R-RECENT-001",
            cashier=self.manager,
            status=SaleStatus.PAID,
            subtotal=Decimal("30.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("30.00"),
            paid_total=Decimal("30.00"),
        )
        self.recent_sale_item = SaleItem.objects.create(
            sale=self.recent_sale,
            product=self.product,
            qty=Decimal("2"),
            unit_price=Decimal("15.00"),
            line_total=Decimal("30.00"),
        )
        Sale.objects.filter(id=self.recent_sale.id).update(created_at=timezone.now())

        self.old_sale = Sale.objects.create(
            receipt_no="R-OLD-001",
            cashier=self.manager,
            status=SaleStatus.PAID,
            subtotal=Decimal("15.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("15.00"),
            paid_total=Decimal("15.00"),
        )
        SaleItem.objects.create(
            sale=self.old_sale,
            product=self.product,
            qty=Decimal("1"),
            unit_price=Decimal("15.00"),
            line_total=Decimal("15.00"),
        )
        old_timestamp = timezone.now() - timedelta(days=45)
        Sale.objects.filter(id=self.old_sale.id).update(created_at=old_timestamp)

        self.return_record = Return.objects.create(
            sale=self.recent_sale,
            cashier=self.manager,
            reason="Damaged",
            refund_total=Decimal("15.00"),
        )
        ReturnItem.objects.create(
            return_record=self.return_record,
            sale_item=self.recent_sale_item,
            qty=Decimal("1"),
            line_refund=Decimal("15.00"),
        )
        Return.objects.filter(id=self.return_record.id).update(created_at=timezone.now())

    def test_sales_report_filters_rows_and_generates_pdf(self):
        self.client.force_authenticate(self.manager)
        params = {
            "start_date": (timezone.now() - timedelta(days=1)).date().isoformat(),
            "end_date": timezone.now().date().isoformat(),
        }

        csv_response = self.client.get("/api/v1/reports/sales", {**params, "output": "csv"})
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        csv_text = csv_response.content.decode("utf-8")
        self.assertIn(self.recent_sale.receipt_no, csv_text)
        self.assertNotIn(self.old_sale.receipt_no, csv_text)

        pdf_response = self.client.get("/api/v1/reports/sales", {**params, "output": "pdf"})
        self.assertEqual(pdf_response.status_code, status.HTTP_200_OK)
        self.assertEqual(pdf_response["Content-Type"], "application/pdf")
        self.assertTrue(pdf_response.content.startswith(b"%PDF"))

    def test_sales_report_has_line_evidence_and_exact_product_filter_for_csv_and_pdf(self):
        other_product = Product.objects.create(
            sku="SKU-RPT-OTHER",
            name="Other Report Product",
            unit="pcs",
            selling_price=Decimal("7.00"),
        )
        other_sale = Sale.objects.create(
            receipt_no="R-OTHER-001",
            cashier=self.manager,
            status=SaleStatus.PAID,
            subtotal=Decimal("7.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("7.00"),
            paid_total=Decimal("7.00"),
        )
        SaleItem.objects.create(
            sale=other_sale,
            product=other_product,
            qty=Decimal("1"),
            unit_price=Decimal("7.00"),
            line_total=Decimal("7.00"),
        )
        today = timezone.now().date().isoformat()
        params = {
            "start_date": today,
            "end_date": today,
            "product_id": str(self.product.id),
        }
        self.client.force_authenticate(self.manager)

        csv_response = self.client.get("/api/v1/reports/sales", {**params, "output": "csv"})
        csv_text = csv_response.content.decode("utf-8")
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        self.assertIn(
            "Receipt No.,Date,Product,SKU,Quantity,Selling Price,Discount,Cashier,Returned Quantity,Final Amount",
            csv_text,
        )
        self.assertIn(self.product.sku, csv_text)
        self.assertNotIn(other_product.sku, csv_text)
        self.assertIn(",1.00,15.00", csv_text)

        with patch("reports.views._pdf_response") as pdf_response:
            pdf_response.return_value = HttpResponse(b"%PDF", content_type="application/pdf")
            response = self.client.get("/api/v1/reports/sales", {**params, "output": "pdf"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        pdf_headers = pdf_response.call_args.args[2]
        pdf_rows = pdf_response.call_args.args[3]
        self.assertEqual(pdf_headers[0], "Receipt No.")
        self.assertTrue(pdf_rows)
        self.assertTrue(all(row[3] == self.product.sku for row in pdf_rows))

    def test_sales_report_rejects_unknown_product_filter(self):
        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/reports/sales",
            {
                "output": "csv",
                "product_id": "00000000-0000-0000-0000-000000000000",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_sales_report_keeps_archived_product_history(self):
        archived_product = Product.objects.create(
            sku="SKU-RPT-ARCHIVED",
            name="Archived Report Product",
            unit="pcs",
            selling_price=Decimal("9.00"),
            is_active=False,
        )
        archived_sale = Sale.objects.create(
            receipt_no="R-ARCHIVED-001",
            cashier=self.manager,
            status=SaleStatus.PAID,
            subtotal=Decimal("9.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("9.00"),
            paid_total=Decimal("9.00"),
        )
        SaleItem.objects.create(
            sale=archived_sale,
            product=archived_product,
            qty=Decimal("1"),
            unit_price=Decimal("9.00"),
            line_total=Decimal("9.00"),
        )

        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/reports/sales",
            {"output": "csv", "product_id": str(archived_product.id)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(archived_product.sku, response.content.decode("utf-8"))

    def test_stock_report_filters_the_same_product_in_csv_and_pdf(self):
        other_product = Product.objects.create(
            sku="SKU-STOCK-B",
            name="Other Stock Product",
            unit="pcs",
            selling_price=Decimal("8.00"),
        )
        other_balance = InventoryBalance.objects.get(product=other_product)
        other_balance.quantity_on_hand = Decimal("9")
        other_balance.save()
        self.client.force_authenticate(self.manager)
        params = {"product_id": str(self.product.id)}

        csv_response = self.client.get(
            "/api/v1/reports/stock-on-hand",
            {**params, "output": "csv"},
        )
        csv_text = csv_response.content.decode("utf-8")
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        self.assertIn(self.product.sku, csv_text)
        self.assertNotIn(other_product.sku, csv_text)

        with patch("reports.views._pdf_response") as pdf_response:
            pdf_response.return_value = HttpResponse(b"%PDF", content_type="application/pdf")
            response = self.client.get(
                "/api/v1/reports/stock-on-hand",
                {**params, "output": "pdf"},
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(pdf_response.call_args.args[3])
        self.assertTrue(
            all(row[0] == self.product.sku for row in pdf_response.call_args.args[3])
        )
        self.assertIn(self.product.sku, pdf_response.call_args.kwargs["subtitle"])

    def test_movements_report_combines_product_and_date_filters_for_csv_and_pdf(self):
        other_product = Product.objects.create(
            sku="SKU-MOVE-B",
            name="Other Movement Product",
            unit="pcs",
            selling_price=Decimal("8.00"),
        )
        recent_a = StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.ADJUSTMENT,
            qty_delta=Decimal("2"),
            reason="Recent A",
            performed_by=self.manager,
        )
        StockTransaction.objects.create(
            product=other_product,
            type=StockTransactionType.ADJUSTMENT,
            qty_delta=Decimal("3"),
            reason="Recent B",
            performed_by=self.manager,
        )
        old_a = StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.ADJUSTMENT,
            qty_delta=Decimal("4"),
            reason="Old A",
            performed_by=self.manager,
        )
        StockTransaction.objects.filter(id=old_a.id).update(
            created_at=timezone.now() - timedelta(days=45)
        )
        today = timezone.localdate().isoformat()
        params = {
            "start_date": today,
            "end_date": today,
            "product_id": str(self.product.id),
        }
        self.client.force_authenticate(self.manager)

        csv_response = self.client.get(
            "/api/v1/reports/movements",
            {**params, "output": "csv"},
        )
        csv_text = csv_response.content.decode("utf-8")
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        self.assertIn(recent_a.reason, csv_text)
        self.assertNotIn(other_product.sku, csv_text)
        self.assertNotIn("Old A", csv_text)

        with patch("reports.views._pdf_response") as pdf_response:
            pdf_response.return_value = HttpResponse(b"%PDF", content_type="application/pdf")
            response = self.client.get(
                "/api/v1/reports/movements",
                {**params, "output": "pdf"},
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        pdf_rows = pdf_response.call_args.args[3]
        self.assertTrue(pdf_rows)
        self.assertTrue(all(row[2] == self.product.sku for row in pdf_rows))

    def test_returns_report_filters_return_items_and_product_refunds(self):
        other_product = Product.objects.create(
            sku="SKU-RETURN-B",
            name="Other Returned Product",
            unit="pcs",
            selling_price=Decimal("7.00"),
        )
        other_sale_item = SaleItem.objects.create(
            sale=self.recent_sale,
            product=other_product,
            qty=Decimal("1"),
            unit_price=Decimal("7.00"),
            line_total=Decimal("7.00"),
        )
        ReturnItem.objects.create(
            return_record=self.return_record,
            sale_item=other_sale_item,
            qty=Decimal("1"),
            line_refund=Decimal("7.00"),
        )
        today = timezone.localdate().isoformat()
        params = {
            "start_date": today,
            "end_date": today,
            "product_id": str(self.product.id),
        }
        self.client.force_authenticate(self.manager)

        csv_response = self.client.get(
            "/api/v1/reports/returns",
            {**params, "output": "csv"},
        )
        csv_text = csv_response.content.decode("utf-8")
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        self.assertIn(
            "Product,SKU,Returned Quantity,Product Refund",
            csv_text,
        )
        self.assertIn(self.product.sku, csv_text)
        self.assertNotIn(other_product.sku, csv_text)
        self.assertIn(",1.00,15.00", csv_text)

        with patch("reports.views._pdf_response") as pdf_response:
            pdf_response.return_value = HttpResponse(b"%PDF", content_type="application/pdf")
            response = self.client.get(
                "/api/v1/reports/returns",
                {**params, "output": "pdf"},
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        pdf_rows = pdf_response.call_args.args[3]
        self.assertTrue(pdf_rows)
        self.assertTrue(all(row[6] == self.product.sku for row in pdf_rows))
        self.assertTrue(all(row[8] == Decimal("15.00") for row in pdf_rows))

    def test_all_reports_reject_invalid_and_unknown_product_ids(self):
        self.client.force_authenticate(self.manager)
        paths = (
            "/api/v1/reports/stock-on-hand",
            "/api/v1/reports/movements",
            "/api/v1/reports/sales",
            "/api/v1/reports/returns",
        )
        for path in paths:
            for product_id in (
                "not-a-uuid",
                "00000000-0000-0000-0000-000000000000",
            ):
                with self.subTest(path=path, product_id=product_id):
                    response = self.client.get(
                        path,
                        {"output": "csv", "product_id": product_id},
                    )
                    self.assertEqual(
                        response.status_code,
                        status.HTTP_400_BAD_REQUEST,
                    )
                    self.assertEqual(
                        response.data["product_id"],
                        "Select a valid product.",
                    )

    def test_filtered_report_filename_contains_product_and_dates(self):
        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/reports/sales",
            {
                "output": "pdf",
                "product_id": str(self.product.id),
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(
            'filename="sales_SKU-RPT_2026-07-01_to_2026-07-31.pdf"',
            response["Content-Disposition"],
        )

    def test_returns_report_filters_rows(self):
        self.client.force_authenticate(self.manager)
        params = {
            "start_date": (timezone.now() - timedelta(days=1)).date().isoformat(),
            "end_date": timezone.now().date().isoformat(),
        }

        response = self.client.get("/api/v1/reports/returns", {**params, "output": "csv"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        csv_text = response.content.decode("utf-8")
        self.assertIn(str(self.return_record.id), csv_text)
        self.assertNotIn("R-OLD-001", csv_text)

    def test_cashier_cannot_download_manager_reports(self):
        cashier = User.objects.create_user(
            email="report-cashier@example.com",
            username="report-cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.client.force_authenticate(cashier)

        response = self.client.get("/api/v1/reports/sales", {"output": "csv"})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_report_output_is_rejected(self):
        self.client.force_authenticate(self.manager)

        response = self.client.get("/api/v1/reports/sales", {"output": "invalid"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_sales_report_generates_xlsx(self):
        import openpyxl
        from io import BytesIO
        self.client.force_authenticate(self.manager)
        params = {
            "start_date": (timezone.now() - timedelta(days=1)).date().isoformat(),
            "end_date": timezone.now().date().isoformat(),
        }

        response = self.client.get("/api/v1/reports/sales", {**params, "output": "xlsx"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        
        # Verify it opens successfully with openpyxl
        wb = openpyxl.load_workbook(BytesIO(response.content))
        self.assertIn("Sales", wb.sheetnames)
        ws = wb.active
        self.assertEqual(ws["A1"].value, "Sales")
        self.assertEqual(ws["A4"].value, "Receipt No.")
        self.assertEqual(ws["A5"].value, self.recent_sale.receipt_no)

    def test_movements_report_references_are_human_readable(self):
        # Create a movement transaction referencing a sale
        tx = StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.SALE,
            qty_delta=Decimal("-2"),
            performed_by=self.manager,
            reference_type="sale",
            reference_id=self.recent_sale.id,
        )
        self.client.force_authenticate(self.manager)
        
        response = self.client.get("/api/v1/reports/movements", {"output": "csv"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        content = response.content.decode("utf-8")
        self.assertIn(self.recent_sale.receipt_no, content)
        self.assertNotIn(str(self.recent_sale.id), content)
