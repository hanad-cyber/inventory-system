from decimal import Decimal
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from rest_framework import status
from rest_framework.test import APITestCase
from django.utils import timezone

from accounts.models import User, UserRole
from catalog.models import Product
from inventory.models import InventoryBalance, StockTransaction, StockTransactionType
from pos.models import Payment, PaymentMethod, Return, ReturnItem, Sale, SaleItem, SaleStatus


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

    def create_timed_sale(
        self,
        *,
        receipt_no,
        created_at,
        paid_total,
        subtotal=None,
        discount=Decimal("0.00"),
    ):
        subtotal = Decimal(subtotal if subtotal is not None else paid_total)
        paid_total = Decimal(paid_total)
        sale = Sale.objects.create(
            receipt_no=receipt_no,
            cashier=self.cashier,
            status=SaleStatus.PAID,
            subtotal=subtotal,
            tax=Decimal("0.00"),
            discount=Decimal(discount),
            total=paid_total,
            paid_total=paid_total,
        )
        item = SaleItem.objects.create(
            sale=sale,
            product=self.product,
            qty=Decimal("1"),
            unit_price=subtotal,
            line_total=subtotal,
        )
        Sale.objects.filter(id=sale.id).update(created_at=created_at)
        sale.refresh_from_db()
        return sale, item

    def create_timed_return(self, *, sale, sale_item, created_at, refund_total):
        refund_total = Decimal(refund_total)
        return_record = Return.objects.create(
            sale=sale,
            cashier=self.cashier,
            reason="Revenue graph test refund",
            refund_total=refund_total,
        )
        ReturnItem.objects.create(
            return_record=return_record,
            sale_item=sale_item,
            qty=Decimal("1"),
            line_refund=refund_total,
        )
        Return.objects.filter(id=return_record.id).update(created_at=created_at)
        return return_record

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

    def test_dashboard_uses_shared_product_level_sales_totals(self):
        second_product = Product.objects.create(
            sku="SKU-ANA-SECOND",
            name="Second Analytics Product",
            unit="pcs",
            selling_price=Decimal("10.00"),
        )
        sale = Sale.objects.create(
            receipt_no="R-202607300001",
            cashier=self.cashier,
            status=SaleStatus.PAID,
            subtotal=Decimal("30.00"),
            tax=Decimal("0.00"),
            discount=Decimal("3.00"),
            total=Decimal("27.00"),
            paid_total=Decimal("27.00"),
        )
        first_item = SaleItem.objects.create(
            sale=sale,
            product=self.product,
            qty=Decimal("2"),
            unit_price=Decimal("10.00"),
            line_total=Decimal("20.00"),
        )
        SaleItem.objects.create(
            sale=sale,
            product=second_product,
            qty=Decimal("1"),
            unit_price=Decimal("10.00"),
            line_total=Decimal("10.00"),
        )
        return_record = Return.objects.create(
            sale=sale,
            cashier=self.cashier,
            reason="One item returned",
            refund_total=Decimal("9.00"),
        )
        ReturnItem.objects.create(
            return_record=return_record,
            sale_item=first_item,
            qty=Decimal("1"),
            line_refund=Decimal("9.00"),
        )

        today = timezone.now().date().isoformat()
        self.client.force_authenticate(self.manager)
        all_response = self.client.get(
            "/api/v1/analytics/dashboard",
            {"start_date": today, "end_date": today},
        )
        product_response = self.client.get(
            "/api/v1/analytics/dashboard",
            {
                "start_date": today,
                "end_date": today,
                "product_id": str(self.product.id),
            },
        )

        self.assertEqual(all_response.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(all_response.data["summary"]["units_sold"])), Decimal("3"))
        self.assertEqual(Decimal(str(all_response.data["summary"]["units_returned"])), Decimal("1"))
        self.assertEqual(Decimal(str(all_response.data["summary"]["net_units_sold"])), Decimal("2"))
        self.assertEqual(Decimal(str(all_response.data["summary"]["sales_revenue"])), Decimal("18.00"))

        self.assertEqual(product_response.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(product_response.data["summary"]["units_sold"])), Decimal("2"))
        self.assertEqual(Decimal(str(product_response.data["summary"]["units_returned"])), Decimal("1"))
        self.assertEqual(Decimal(str(product_response.data["summary"]["net_units_sold"])), Decimal("1"))
        self.assertEqual(Decimal(str(product_response.data["summary"]["sales_revenue"])), Decimal("9.00"))
        self.assertEqual(Decimal(str(product_response.data["summary"]["current_stock"])), Decimal("20"))
        self.assertEqual(len(product_response.data["charts"]["best_selling_products"]), 1)

    def test_dashboard_rejects_unknown_product_filter(self):
        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/analytics/dashboard",
            {"product_id": "00000000-0000-0000-0000-000000000000"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_dashboard_excludes_inactive_products_from_current_inventory_data(self):
        inactive_product = Product.objects.create(
            sku="SKU-ANA-INACTIVE",
            name="Inactive Analytics Product",
            unit="pcs",
            selling_price=Decimal("8.00"),
            reorder_level=Decimal("5"),
            is_active=False,
        )
        inactive_balance = InventoryBalance.objects.get(product=inactive_product)
        inactive_balance.quantity_on_hand = Decimal("2")
        inactive_balance.save()

        self.client.force_authenticate(self.manager)
        response = self.client.get("/api/v1/analytics/dashboard")
        product_response = self.client.get(
            "/api/v1/analytics/dashboard",
            {"product_id": str(inactive_product.id)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["summary"]["total_products"], 1)
        self.assertEqual(
            Decimal(str(response.data["summary"]["current_stock"])),
            Decimal("20"),
        )
        self.assertEqual(response.data["summary"]["low_stock_count"], 0)
        self.assertEqual(response.data["low_stock_products"], [])
        self.assertEqual(product_response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_dashboard_revenue_graph_groups_hourly_and_matches_discounted_refunded_total(self):
        mogadishu = ZoneInfo("Africa/Mogadishu")
        first_sale, first_item = self.create_timed_sale(
            receipt_no="R-GRAPH-HOUR-1",
            created_at=datetime(2026, 7, 30, 9, 15, tzinfo=mogadishu),
            subtotal="100.00",
            discount="10.00",
            paid_total="90.00",
        )
        self.create_timed_sale(
            receipt_no="R-GRAPH-HOUR-2",
            created_at=datetime(2026, 7, 30, 11, 45, tzinfo=mogadishu),
            paid_total="50.00",
        )
        self.create_timed_return(
            sale=first_sale,
            sale_item=first_item,
            created_at=datetime(2026, 7, 30, 12, 5, tzinfo=mogadishu),
            refund_total="20.00",
        )

        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/analytics/dashboard",
            {
                "start_date": "2026-07-30",
                "end_date": "2026-07-30",
                "revenue_grouping": "hour",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        bars = response.data["charts"]["revenue_trend"]
        self.assertEqual([bar["amount_minor"] for bar in bars], [9000, 5000, -2000])
        self.assertEqual([bar["x_label"] for bar in bars], ["9 AM", "11 AM", "12 PM"])
        self.assertEqual(sum(bar["amount_minor"] for bar in bars), 12000)
        self.assertEqual(
            Decimal(str(response.data["summary"]["sales_revenue"])),
            Decimal("120.00"),
        )

    def test_dashboard_revenue_graph_groups_daily_and_includes_local_day_boundaries(self):
        mogadishu = ZoneInfo("Africa/Mogadishu")
        first_sale, first_item = self.create_timed_sale(
            receipt_no="R-GRAPH-DAY-1",
            created_at=datetime(2026, 7, 1, 0, 0, tzinfo=mogadishu),
            paid_total="10.25",
        )
        self.create_timed_sale(
            receipt_no="R-GRAPH-DAY-2",
            created_at=datetime(2026, 7, 3, 23, 59, 59, tzinfo=mogadishu),
            paid_total="20.00",
        )
        self.create_timed_return(
            sale=first_sale,
            sale_item=first_item,
            created_at=datetime(2026, 7, 4, 0, 0, tzinfo=mogadishu),
            refund_total="2.25",
        )
        self.create_timed_sale(
            receipt_no="R-GRAPH-DAY-OUTSIDE",
            created_at=datetime(2026, 7, 8, 0, 0, tzinfo=mogadishu),
            paid_total="99.00",
        )

        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/analytics/dashboard",
            {
                "start_date": "2026-07-01",
                "end_date": "2026-07-07",
                "revenue_grouping": "day",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        bars = response.data["charts"]["revenue_trend"]
        self.assertEqual([bar["amount_minor"] for bar in bars], [1025, 2000, -225])
        self.assertEqual([bar["x_label"] for bar in bars], ["Jul 01", "Jul 03", "Jul 04"])
        self.assertEqual(sum(bar["amount_minor"] for bar in bars), 2800)
        self.assertEqual(
            Decimal(str(response.data["summary"]["sales_revenue"])),
            Decimal("28.00"),
        )

    def test_dashboard_revenue_graph_groups_monthly_and_matches_total(self):
        mogadishu = ZoneInfo("Africa/Mogadishu")
        january_sale, january_item = self.create_timed_sale(
            receipt_no="R-GRAPH-MONTH-1",
            created_at=datetime(2025, 1, 15, 8, 0, tzinfo=mogadishu),
            paid_total="100.00",
        )
        self.create_timed_sale(
            receipt_no="R-GRAPH-MONTH-2",
            created_at=datetime(2025, 3, 10, 14, 0, tzinfo=mogadishu),
            paid_total="200.00",
        )
        self.create_timed_return(
            sale=january_sale,
            sale_item=january_item,
            created_at=datetime(2025, 4, 1, 10, 0, tzinfo=mogadishu),
            refund_total="50.00",
        )

        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/analytics/dashboard",
            {
                "start_date": "2025-01-01",
                "end_date": "2025-12-31",
                "revenue_grouping": "month",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        bars = response.data["charts"]["revenue_trend"]
        self.assertEqual([bar["amount_minor"] for bar in bars], [10000, 20000, -5000])
        self.assertEqual([bar["x_label"] for bar in bars], ["Jan 2025", "Mar 2025", "Apr 2025"])
        self.assertEqual(sum(bar["amount_minor"] for bar in bars), 25000)
        self.assertEqual(
            Decimal(str(response.data["summary"]["sales_revenue"])),
            Decimal("250.00"),
        )

    def test_dashboard_rejects_unknown_revenue_grouping(self):
        self.client.force_authenticate(self.manager)
        response = self.client.get(
            "/api/v1/analytics/dashboard",
            {"revenue_grouping": "quarter"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
