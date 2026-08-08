from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.http import HttpResponse
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from catalog.models import Product
from inventory.models import InventoryBalance, StockTransaction, StockTransactionType
from pos.models import CashierShift, Return, ReturnItem, Sale, SaleItem, SaleStatus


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
            "start_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
            "end_date": timezone.localdate().isoformat(),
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
        today = timezone.localdate().isoformat()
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
            "Product,SKU,Returned Quantity,Return Credit,Replacement Value,Cash Refund,Customer Pays",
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
        self.assertTrue(all(row[10] == Decimal("10.23") for row in pdf_rows))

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
            "start_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
            "end_date": timezone.localdate().isoformat(),
        }

        response = self.client.get("/api/v1/reports/returns", {**params, "output": "csv"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        csv_text = response.content.decode("utf-8")
        self.assertIn(f"RET-{str(self.return_record.id).replace('-', '').upper()[:8]}", csv_text)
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
            "start_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
            "end_date": timezone.localdate().isoformat(),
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

    def test_movements_report_pdf_layout_and_uuid(self):
        # Create a movement transaction referencing a sale
        tx = StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.SALE,
            qty_delta=Decimal("-2"),
            performed_by=self.manager,
            reference_type="sale",
            reference_id=self.recent_sale.id,
            reason="Sold items",
        )
        self.client.force_authenticate(self.manager)
        response = self.client.get("/api/v1/reports/movements", {"output": "pdf"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(len(response.content) > 0)

    def test_xlsx_formatting_and_dates_and_quantities(self):
        import openpyxl
        from io import BytesIO
        from datetime import datetime
        # Create transaction
        tx = StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.SALE,
            qty_delta=Decimal("40"),
            performed_by=self.manager,
            reference_type="sale",
            reference_id=self.recent_sale.id,
            reason="Test details",
        )
        self.client.force_authenticate(self.manager)
        response = self.client.get("/api/v1/reports/movements", {"output": "xlsx"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        wb = openpyxl.load_workbook(BytesIO(response.content))
        ws = wb.active
        
        # Gridlines hidden
        self.assertFalse(ws.views.sheetView[0].showGridLines)
        
        # Frozen panes
        self.assertEqual(ws.freeze_panes, "A5")
        
        # AutoFilter
        self.assertTrue(ws.auto_filter.ref.startswith("A4:"))
        
        # Title and subtitle merged
        merged_ranges = [str(r) for r in ws.merged_cells.ranges]
        self.assertTrue(any("A1:G1" in r for r in merged_ranges))
        self.assertTrue(any("A2:G2" in r for r in merged_ranges))
        
        # Dates as real datetime
        self.assertIsInstance(ws["A5"].value, datetime)
        self.assertEqual(ws["A5"].number_format, 'dd mmm yyyy, hh:mm AM/PM')
        
        # Movement quantities as real numeric
        qty_val = ws["E5"].value
        self.assertIsInstance(qty_val, (int, float))
        self.assertEqual(qty_val, 40)
        self.assertEqual(ws["E5"].number_format, '+0.##;-0.##;0')
        
        # Capitalized type
        self.assertEqual(ws["B5"].value, "Sale")

    def test_money_cells_in_excel(self):
        import openpyxl
        from io import BytesIO
        self.client.force_authenticate(self.manager)
        response = self.client.get("/api/v1/reports/sales", {"output": "xlsx"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        wb = openpyxl.load_workbook(BytesIO(response.content))
        ws = wb.active
        
        selling_price_val = ws["F5"].value
        self.assertIsInstance(selling_price_val, (int, float))
        self.assertEqual(selling_price_val, 15.0)
        self.assertEqual(ws["F5"].number_format, '"$"#,##0.00')

    def test_returns_short_ref_instead_of_uuid(self):
        import openpyxl
        from io import BytesIO
        self.client.force_authenticate(self.manager)
        
        # Excel
        response = self.client.get("/api/v1/reports/returns", {"output": "xlsx"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        wb = openpyxl.load_workbook(BytesIO(response.content))
        ws = wb.active
        self.assertEqual(ws["B4"].value, "Return Ref")
        ref_val = ws["B5"].value
        self.assertTrue(ref_val.startswith("RET-"))
        self.assertNotIn(str(self.return_record.id), ref_val)
        
        # PDF
        response = self.client.get("/api/v1/reports/returns", {"output": "pdf"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(len(response.content) > 0)

    def test_empty_reports_generate_valid_files(self):
        import openpyxl
        from io import BytesIO
        self.client.force_authenticate(self.manager)
        empty_params = {
            "start_date": "2010-01-01",
            "end_date": "2010-01-02",
        }

        response = self.client.get("/api/v1/reports/sales", {**empty_params, "output": "xlsx"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        wb = openpyxl.load_workbook(BytesIO(response.content))
        ws = wb.active
        self.assertEqual(ws["A5"].value, "No records found")

        response = self.client.get("/api/v1/reports/sales", {**empty_params, "output": "pdf"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(len(response.content) > 0)

    def test_pdf_escapes_user_entered_report_text_and_csv_uses_excel_safe_utf8(self):
        special_product = Product.objects.create(
            sku="SKU-USB-AND",
            name="USB & Cable <Pro>",
            unit="pcs",
            selling_price=Decimal("12.00"),
        )
        StockTransaction.objects.create(
            product=special_product,
            type=StockTransactionType.ADJUSTMENT,
            qty_delta=Decimal("1"),
            reason="Replacement & inspection <passed>",
            performed_by=self.manager,
        )
        self.client.force_authenticate(self.manager)

        pdf_response = self.client.get("/api/v1/reports/movements", {"output": "pdf"})
        csv_response = self.client.get("/api/v1/reports/movements", {"output": "csv"})

        self.assertEqual(pdf_response.status_code, status.HTTP_200_OK)
        self.assertTrue(pdf_response.content.startswith(b"%PDF"))
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        self.assertEqual(csv_response["Content-Type"], "text/csv; charset=utf-8")
        self.assertTrue(csv_response.content.startswith(b"\xef\xbb\xbf"))
        self.assertIn(special_product.name, csv_response.content.decode("utf-8-sig"))

    @patch("reports.views.PDF_REPORT_ROW_LIMIT", 1)
    @patch("reports.views._pdf_response")
    def test_pdf_detail_row_limit_is_disclosed(self, pdf_response):
        StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.ADJUSTMENT,
            qty_delta=Decimal("1"),
            reason="First movement",
            performed_by=self.manager,
        )
        StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.ADJUSTMENT,
            qty_delta=Decimal("2"),
            reason="Second movement",
            performed_by=self.manager,
        )
        pdf_response.return_value = HttpResponse(b"%PDF", content_type="application/pdf")
        self.client.force_authenticate(self.manager)

        response = self.client.get("/api/v1/reports/movements", {"output": "pdf"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(pdf_response.call_args.args[3]), 1)
        self.assertIn("first 1 matching rows", pdf_response.call_args.kwargs["subtitle"])

    def test_sales_preview_uses_the_same_product_filter_and_totals_as_exports(self):
        other_product = Product.objects.create(
            sku="SKU-PREVIEW-OTHER",
            name="Other Preview Product",
            unit="pcs",
            selling_price=Decimal("8.00"),
        )
        other_sale = Sale.objects.create(
            receipt_no="R-PREVIEW-OTHER",
            cashier=self.manager,
            status=SaleStatus.PAID,
            subtotal=Decimal("8.00"),
            total=Decimal("8.00"),
            paid_total=Decimal("8.00"),
        )
        SaleItem.objects.create(
            sale=other_sale,
            product=other_product,
            qty=Decimal("1"),
            unit_price=Decimal("8.00"),
            line_total=Decimal("8.00"),
        )
        self.client.force_authenticate(self.manager)
        params = {"product_id": str(self.product.id), "start_date": timezone.localdate().isoformat(), "end_date": timezone.localdate().isoformat()}

        preview = self.client.get("/api/v1/reports/sales/preview", params)
        csv_response = self.client.get("/api/v1/reports/sales", {**params, "output": "csv"})
        xlsx_response = self.client.get("/api/v1/reports/sales", {**params, "output": "xlsx"})
        pdf_response = self.client.get("/api/v1/reports/sales", {**params, "output": "pdf"})

        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(preview.data["count"], 1)
        self.assertEqual(preview.data["summary"]["completed_sale_count"], 1)
        self.assertEqual(Decimal(preview.data["summary"]["gross_sales"]), Decimal("30.00"))
        self.assertEqual(Decimal(preview.data["summary"]["return_credits"]), Decimal("15.00"))
        self.assertEqual(Decimal(preview.data["summary"]["cash_refunds"]), Decimal("15.00"))
        self.assertEqual(Decimal(preview.data["summary"]["net_sales"]), Decimal("15.00"))
        self.assertEqual(preview.data["results"][0]["sku"], self.product.sku)
        self.assertNotIn(other_product.sku, csv_response.content.decode("utf-8-sig"))
        self.assertTrue(xlsx_response.content.startswith(b"PK"))
        self.assertTrue(pdf_response.content.startswith(b"%PDF"))

    def test_movement_preview_is_paginated_but_csv_contains_the_complete_filtered_data(self):
        StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.ADJUSTMENT,
            qty_delta=Decimal("2"),
            reason="Preview page one",
            performed_by=self.manager,
        )
        StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.ISSUE,
            qty_delta=Decimal("-1"),
            reason="Preview page two",
            performed_by=self.manager,
        )
        self.client.force_authenticate(self.manager)
        params = {"product_id": str(self.product.id), "page": 1, "page_size": 1}

        preview = self.client.get("/api/v1/reports/movements/preview", params)
        csv_response = self.client.get("/api/v1/reports/movements", {"product_id": str(self.product.id), "output": "csv"})

        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(preview.data["count"], 2)
        self.assertEqual(len(preview.data["results"]), 1)
        self.assertEqual(Decimal(preview.data["summary"]["total_stock_in"]), Decimal("2"))
        self.assertEqual(Decimal(preview.data["summary"]["total_stock_out"]), Decimal("1"))
        self.assertEqual(Decimal(preview.data["summary"]["net_stock_change"]), Decimal("1"))
        csv_text = csv_response.content.decode("utf-8-sig")
        self.assertIn("Preview page one", csv_text)
        self.assertIn("Preview page two", csv_text)

    def test_preview_permissions_and_empty_results_are_controlled(self):
        clerk = User.objects.create_user(
            email="reports-preview-clerk@example.com",
            username="reports-preview-clerk",
            password="StrongPass123!",
            role=UserRole.CLERK,
        )
        self.client.force_authenticate(clerk)
        self.assertEqual(
            self.client.get("/api/v1/reports/returns/preview").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/reports/returns/preview",
            {"start_date": "2010-01-01", "end_date": "2010-01-02"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_preview_summary_cards_cover_stock_movements_and_returns(self):
        StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.PURCHASE,
            qty_delta=Decimal("4"),
            reason="Preview receipt",
            performed_by=self.manager,
        )
        self.client.force_authenticate(self.manager)

        stock = self.client.get("/api/v1/reports/stock-on-hand/preview")
        movements = self.client.get("/api/v1/reports/movements/preview")
        returns = self.client.get("/api/v1/reports/returns/preview")

        self.assertEqual(stock.status_code, status.HTTP_200_OK)
        self.assertEqual(stock.data["summary"]["product_count"], 1)
        self.assertEqual(Decimal(stock.data["summary"]["total_quantity_on_hand"]), Decimal("25"))
        self.assertEqual(movements.data["summary"]["movement_count"], 1)
        self.assertEqual(Decimal(movements.data["summary"]["total_stock_in"]), Decimal("4"))
        self.assertEqual(Decimal(movements.data["summary"]["net_stock_change"]), Decimal("4"))
        self.assertEqual(returns.data["summary"]["return_count"], 1)
        self.assertEqual(Decimal(returns.data["summary"]["quantity_returned"]), Decimal("1"))
        self.assertEqual(Decimal(returns.data["summary"]["return_credit"]), Decimal("15.00"))
        self.assertEqual(Decimal(returns.data["summary"]["cash_refunded"]), Decimal("15.00"))
        self.assertEqual(returns.data["summary"]["affected_sales_count"], 1)

    def test_admin_can_access_preview(self):
        admin = User.objects.create_user(
            email="reports-preview-admin@example.com",
            username="reports-preview-admin",
            password="StrongPass123!",
            role=UserRole.ADMIN,
        )
        self.client.force_authenticate(admin)

        response = self.client.get("/api/v1/reports/stock-on-hand/preview")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_reorder_level_zero_disables_low_stock_alert_in_stock_preview(self):
        zero_threshold = Product.objects.create(
            sku="SKU-NO-THRESHOLD",
            name="No threshold product",
            unit="pcs",
            selling_price=Decimal("10.00"),
            reorder_level=Decimal("0"),
        )
        InventoryBalance.objects.filter(product=zero_threshold).update(quantity_on_hand=Decimal("0"))
        self.product.reorder_level = Decimal("25")
        self.product.save(update_fields=["reorder_level"])
        self.client.force_authenticate(self.manager)

        response = self.client.get("/api/v1/reports/stock-on-hand/preview")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["summary"]["low_stock_count"], 1)

    def test_exchange_reports_return_credit_cash_refund_and_traceable_replacement_movement(self):
        returned_product = Product.objects.create(
            sku="SKU-EXCHANGE-RETURN",
            name="Exchange Return Product",
            unit="pcs",
            selling_price=Decimal("1350.00"),
        )
        replacement_product = Product.objects.create(
            sku="SKU-EXCHANGE-REPLACEMENT",
            name="Exchange Replacement Product",
            unit="pcs",
            selling_price=Decimal("1344.00"),
        )
        original_sale = Sale.objects.create(
            receipt_no="R-EXCHANGE-ORIGINAL",
            cashier=self.manager,
            status=SaleStatus.PAID,
            subtotal=Decimal("1350.00"),
            total=Decimal("1350.00"),
            paid_total=Decimal("1350.00"),
        )
        original_item = SaleItem.objects.create(
            sale=original_sale, product=returned_product, qty=Decimal("1"),
            unit_price=Decimal("1350.00"), line_total=Decimal("1350.00"),
        )
        replacement_sale = Sale.objects.create(
            receipt_no="R-EXCHANGE-REPLACEMENT",
            cashier=self.manager,
            status=SaleStatus.PAID,
            subtotal=Decimal("1344.00"),
            total=Decimal("1344.00"),
            paid_total=Decimal("1344.00"),
        )
        SaleItem.objects.create(
            sale=replacement_sale, product=replacement_product, qty=Decimal("1"),
            unit_price=Decimal("1344.00"), line_total=Decimal("1344.00"),
        )
        exchange_return = Return.objects.create(
            sale=original_sale,
            cashier=self.manager,
            reason="Exchange with cash back",
            refund_total=Decimal("1350.00"),
            exchange_sale=replacement_sale,
            customer_difference=Decimal("-6.00"),
        )
        ReturnItem.objects.create(
            return_record=exchange_return, sale_item=original_item,
            qty=Decimal("1"), line_refund=Decimal("1350.00"),
        )
        StockTransaction.objects.create(
            product=replacement_product,
            type=StockTransactionType.SALE,
            qty_delta=Decimal("-1"),
            performed_by=self.manager,
            reference_type="exchange_sale",
            reference_id=replacement_sale.id,
            reason=f"Exchange sale for {original_sale.receipt_no}",
        )
        self.client.force_authenticate(self.manager)

        returns = self.client.get(
            "/api/v1/reports/returns/preview",
            {"product_id": str(returned_product.id)},
        )
        movements = self.client.get(
            "/api/v1/reports/movements",
            {"output": "csv", "product_id": str(replacement_product.id)},
        )
        sales = self.client.get(
            "/api/v1/reports/sales/preview",
            {"product_id": str(returned_product.id)},
        )

        self.assertEqual(returns.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(returns.data["summary"]["return_credit"]), Decimal("1350.00"))
        self.assertEqual(Decimal(returns.data["summary"]["exchange_value"]), Decimal("1344.00"))
        self.assertEqual(Decimal(returns.data["summary"]["cash_refunded"]), Decimal("6.00"))
        self.assertEqual(Decimal(sales.data["summary"]["return_credits"]), Decimal("1350.00"))
        self.assertEqual(Decimal(sales.data["summary"]["cash_refunds"]), Decimal("6.00"))
        self.assertEqual(Decimal(sales.data["summary"]["net_sales"]), Decimal("0.00"))
        self.assertIn(original_sale.receipt_no, movements.content.decode("utf-8-sig"))


@override_settings(N8N_DAILY_ADMIN_SUMMARY_TOKEN="reports-test-service-token")
class DailyAdminSummaryTests(APITestCase):
    endpoint = "/api/v1/reports/daily-admin-summary/"
    pdf_endpoint = "/api/v1/reports/daily-admin-summary/pdf/"
    token_header = {"HTTP_X_N8N_SERVICE_TOKEN": "reports-test-service-token"}

    def setUp(self):
        self.cashier = User.objects.create_user(
            email="daily-summary-cashier@example.com",
            username="daily-summary-cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.product_number = 0
        self.receipt_number = 0

    def create_product(self, *, reorder_level=Decimal("0"), active=True, on_hand=Decimal("20")):
        self.product_number += 1
        product = Product.objects.create(
            sku=f"SUMMARY-SKU-{self.product_number}",
            name=f"Summary Product {self.product_number}",
            unit="pcs",
            reorder_level=reorder_level,
            selling_price=Decimal("10.00"),
            is_active=active,
        )
        InventoryBalance.objects.filter(product=product).update(quantity_on_hand=on_hand)
        return product

    def create_sale(self, *, product, total, qty, status=SaleStatus.PAID):
        self.receipt_number += 1
        sale = Sale.objects.create(
            receipt_no=f"SUMMARY-{self.receipt_number:04d}",
            cashier=self.cashier,
            status=status,
            subtotal=total,
            tax=Decimal("0"),
            discount=Decimal("0"),
            total=total,
            paid_total=total if status in {SaleStatus.PAID, SaleStatus.REFUNDED} else Decimal("0"),
        )
        SaleItem.objects.create(
            sale=sale,
            product=product,
            qty=qty,
            unit_price=Decimal("10.00"),
            line_total=total,
        )
        return sale

    def set_created_at(self, model, record, selected_date):
        created_at = timezone.make_aware(datetime.combine(selected_date, time(hour=12)))
        model.objects.filter(pk=record.pk).update(created_at=created_at)

    def get_summary(self, params=None, token_header=None):
        return self.client.get(self.endpoint, params or {}, **(token_header or self.token_header))

    def get_pdf(self, params=None, token_header=None):
        return self.client.get(self.pdf_endpoint, params or {}, **(token_header or self.token_header))

    def pdf_text(self, response):
        return response.content.decode("latin-1", errors="ignore")

    def test_normal_completed_sales_count_revenue_and_sold_quantities(self):
        product = self.create_product()
        self.create_sale(product=product, total=Decimal("30.00"), qty=Decimal("3"))
        self.create_sale(product=product, total=Decimal("90.00"), qty=Decimal("9"), status=SaleStatus.DRAFT)

        response = self.get_summary()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["revenue"], "30.00")
        self.assertEqual(response.data["transactions"], 1)
        self.assertEqual(response.data["items_sold"], 3)
        self.assertEqual(response.data["returns"], 0)

    def test_returns_are_counted_and_subtracted_from_completed_sales(self):
        product = self.create_product()
        sale = self.create_sale(product=product, total=Decimal("100.00"), qty=Decimal("10"))
        Return.objects.create(
            sale=sale,
            cashier=self.cashier,
            reason="Customer return",
            refund_total=Decimal("25.00"),
        )

        response = self.get_summary()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["revenue"], "75.00")
        self.assertEqual(response.data["returns"], 1)

    def test_empty_day_returns_zeroes(self):
        response = self.get_summary()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data,
            {
                "date": timezone.localdate().isoformat(),
                "revenue": "0.00",
                "transactions": 0,
                "items_sold": 0,
                "returns": 0,
                "low_stock": 0,
                "open_shifts": 0,
            },
        )

    def test_only_active_low_stock_products_are_counted(self):
        self.create_product(reorder_level=Decimal("10"), on_hand=Decimal("10"))
        self.create_product(reorder_level=Decimal("10"), on_hand=Decimal("11"))
        self.create_product(reorder_level=Decimal("10"), active=False, on_hand=Decimal("0"))

        response = self.get_summary()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["low_stock"], 1)

    def test_only_open_cashier_shifts_are_counted(self):
        CashierShift.objects.create(cashier=self.cashier)
        second_cashier = User.objects.create_user(
            email="daily-summary-cashier-two@example.com",
            username="daily-summary-cashier-two",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        CashierShift.objects.create(cashier=second_cashier)
        closed_shift = CashierShift.objects.create(cashier=User.objects.create_user(
            email="daily-summary-cashier-three@example.com",
            username="daily-summary-cashier-three",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        ))
        CashierShift.objects.filter(pk=closed_shift.pk).update(closed_at=timezone.now())

        response = self.get_summary()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["open_shifts"], 2)

    def test_historical_summary_does_not_include_shifts_opened_after_that_day(self):
        CashierShift.objects.create(cashier=self.cashier)
        yesterday = timezone.localdate() - timedelta(days=1)

        response = self.get_summary({"date": yesterday.isoformat()})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["open_shifts"], 0)

    def test_invalid_token_is_rejected(self):
        response = self.get_summary(token_header={"HTTP_X_N8N_SERVICE_TOKEN": "wrong-token"})

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_date_filter_uses_the_requested_shop_local_day(self):
        product = self.create_product()
        yesterday = timezone.localdate() - timedelta(days=1)
        sale = self.create_sale(product=product, total=Decimal("45.00"), qty=Decimal("4"))
        self.set_created_at(Sale, sale, yesterday)

        response = self.get_summary({"date": yesterday.isoformat()})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["date"], yesterday.isoformat())
        self.assertEqual(response.data["revenue"], "45.00")
        self.assertEqual(response.data["transactions"], 1)
        self.assertEqual(response.data["items_sold"], 4)

    def test_daily_admin_summary_pdf_returns_a_pdf_for_the_requested_date(self):
        yesterday = timezone.localdate() - timedelta(days=1)

        response = self.get_pdf({"date": yesterday.isoformat()})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertIn("AL-RAXMA ELECTRONICS", self.pdf_text(response))
        self.assertIn("Daily Admin Report", self.pdf_text(response))
        self.assertIn(yesterday.isoformat(), self.pdf_text(response))

    def test_pdf_lists_open_and_closed_shift_statuses_for_several_cashiers(self):
        self.cashier.first_name = "Ahmed"
        self.cashier.save(update_fields=["first_name"])
        CashierShift.objects.create(cashier=self.cashier)
        second_cashier = User.objects.create_user(
            email="daily-pdf-mohamed@example.com",
            username="daily-pdf-mohamed",
            password="StrongPass123!",
            first_name="Mohamed",
            role=UserRole.CASHIER,
        )
        closed_shift = CashierShift.objects.create(cashier=second_cashier)
        CashierShift.objects.filter(pk=closed_shift.pk).update(closed_at=timezone.now())

        response = self.get_pdf()
        pdf_text = self.pdf_text(response)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("Ahmed", pdf_text)
        self.assertIn("OPEN", pdf_text)
        self.assertIn("Mohamed", pdf_text)
        self.assertIn("CLOSED", pdf_text)
        self.assertIn("cashier shift is still open", pdf_text)

    def test_pdf_no_data_day_shows_empty_states_and_no_warnings(self):
        response = self.get_pdf()
        pdf_text = self.pdf_text(response)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("No completed sales for this date.", pdf_text)
        self.assertIn("No active low-stock products.", pdf_text)
        self.assertIn("No important warnings today.", pdf_text)

    def test_pdf_includes_reliable_low_stock_warning(self):
        self.create_product(reorder_level=Decimal("5"), on_hand=Decimal("3"))

        response = self.get_pdf()
        pdf_text = self.pdf_text(response)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("Needs review", pdf_text)
        self.assertIn("reorder level", pdf_text)

    def test_pdf_rejects_an_invalid_service_token(self):
        response = self.get_pdf(token_header={"HTTP_X_N8N_SERVICE_TOKEN": "wrong-token"})

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
