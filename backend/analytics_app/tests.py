from decimal import Decimal
from datetime import timedelta

from rest_framework import status
from rest_framework.test import APITestCase
from django.utils import timezone

from accounts.models import User, UserRole
from catalog.models import Product
from inventory.models import InventoryBalance, StockTransaction, StockTransactionType
from pos.models import Payment, PaymentMethod, Return, Sale, SaleItem, SaleStatus


class AnalyticsTests(APITestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            email="analytics-manager@example.com",
            username="analytics-manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.cashier = User.objects.create_user(
            email="analytics-cashier@example.com",
            username="analytics-cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.product = Product.objects.create(
            sku="SKU-ANA",
            name="Analytics Product",
            unit="pcs",
            selling_price=Decimal("12.00"),
        )
        balance = InventoryBalance.objects.get(product=self.product)
        balance.quantity_on_hand = Decimal("20")
        balance.save()
        sale = Sale.objects.create(
            receipt_no="R-202604230001",
            cashier=self.cashier,
            status=SaleStatus.PAID,
            subtotal=Decimal("12.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("12.00"),
            paid_total=Decimal("12.00"),
        )
        SaleItem.objects.create(
            sale=sale,
            product=self.product,
            qty=Decimal("1"),
            unit_price=Decimal("12.00"),
            line_total=Decimal("12.00"),
        )
        Payment.objects.create(
            sale=sale,
            method=PaymentMethod.CASH,
            amount=Decimal("12.00"),
        )
        stock_tx = StockTransaction.objects.create(
            product=self.product,
            type=StockTransactionType.SALE,
            qty_delta=Decimal("-1"),
            performed_by=self.cashier,
            reason="sale",
        )

        old_timestamp = timezone.now() - timedelta(days=45)
        Sale.objects.filter(id=sale.id).update(created_at=old_timestamp)
        Payment.objects.filter(sale=sale).update(created_at=old_timestamp)
        StockTransaction.objects.filter(id=stock_tx.id).update(created_at=old_timestamp)

    def test_dashboard_analytics_returns_200(self):
        self.client.force_authenticate(self.manager)
        response = self.client.get("/api/v1/analytics/dashboard")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("summary", response.data)
        self.assertIn("charts", response.data)

    def test_cashier_analytics_returns_200(self):
        self.client.force_authenticate(self.cashier)
        response = self.client.get("/api/v1/analytics/cashier")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("summary", response.data)
        self.assertIn("throughput", response.data)

    def test_dashboard_analytics_respects_date_range_and_refunds(self):
        recent_sale = Sale.objects.create(
            receipt_no="R-202604230099",
            cashier=self.cashier,
            status=SaleStatus.PAID,
            subtotal=Decimal("24.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("24.00"),
            paid_total=Decimal("24.00"),
        )
        SaleItem.objects.create(
            sale=recent_sale,
            product=self.product,
            qty=Decimal("2"),
            unit_price=Decimal("12.00"),
            line_total=Decimal("24.00"),
        )
        Payment.objects.create(
            sale=recent_sale,
            method=PaymentMethod.CASH,
            amount=Decimal("24.00"),
        )
        Sale.objects.filter(id=recent_sale.id).update(created_at=timezone.now())
        Payment.objects.filter(sale=recent_sale).update(created_at=timezone.now())

        return_record = Return.objects.create(
            sale=recent_sale,
            cashier=self.cashier,
            reason="Partial refund",
            refund_total=Decimal("12.00"),
        )
        Return.objects.filter(id=return_record.id).update(created_at=timezone.now())

        old_sale = Sale.objects.create(
            receipt_no="R-202603010001",
            cashier=self.cashier,
            status=SaleStatus.PAID,
            subtotal=Decimal("10.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            total=Decimal("10.00"),
            paid_total=Decimal("10.00"),
        )
        SaleItem.objects.create(
            sale=old_sale,
            product=self.product,
            qty=Decimal("1"),
            unit_price=Decimal("10.00"),
            line_total=Decimal("10.00"),
        )
        Payment.objects.create(
            sale=old_sale,
            method=PaymentMethod.CASH,
            amount=Decimal("10.00"),
        )
        old_timestamp = timezone.now() - timedelta(days=45)
        Sale.objects.filter(id=old_sale.id).update(created_at=old_timestamp)
        Payment.objects.filter(sale=old_sale).update(created_at=old_timestamp)

        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/analytics/dashboard",
            {
                "start_date": (timezone.now() - timedelta(days=1)).date().isoformat(),
                "end_date": timezone.now().date().isoformat(),
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(response.data["summary"]["total_revenue_30d"])), Decimal("12.00"))
