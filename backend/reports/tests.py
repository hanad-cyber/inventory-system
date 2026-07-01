from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from catalog.models import Product
from inventory.models import InventoryBalance
from pos.models import Return, Sale, SaleItem, SaleStatus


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
        SaleItem.objects.create(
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

        response = self.client.get("/api/v1/reports/sales", {"output": "xlsx"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
