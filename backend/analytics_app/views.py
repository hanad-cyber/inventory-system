from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncHour
from django.utils import timezone
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import RequireAnyPermission, RequirePermission
from catalog.models import Product
from config.date_utils import resolve_date_window
from inventory.models import InventoryBalance, StockTransaction, StockTransactionType
from pos.models import CashierShift, Return, Sale, SaleStatus
from pos.reporting import REVENUE_GROUPINGS, build_sales_activity


def decimal_coalesce(expression, *, max_digits, decimal_places):
    return Coalesce(
        expression,
        Value(Decimal("0")),
        output_field=DecimalField(max_digits=max_digits, decimal_places=decimal_places),
    )


class DashboardAnalyticsView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_dashboard"

    def get(self, request):
        end_date = timezone.now()
        start_date = end_date - timedelta(days=30)
        start_date, end_date = resolve_date_window(
            request,
            default_start=start_date,
            default_end=end_date,
        )

        product = None
        product_id = request.query_params.get("product_id")
        if product_id:
            try:
                product = Product.objects.get(id=product_id, is_active=True)
            except (Product.DoesNotExist, ValueError):
                raise exceptions.ValidationError({"product_id": "Select an active product."})

        revenue_grouping = request.query_params.get("revenue_grouping", "day")
        if revenue_grouping not in REVENUE_GROUPINGS:
            raise exceptions.ValidationError(
                {"revenue_grouping": "Use hour, day or month."}
            )

        inventory_qs = InventoryBalance.objects.select_related("product").filter(
            product__is_active=True
        )
        if product is not None:
            inventory_qs = inventory_qs.filter(product=product)

        total_products = Product.objects.filter(is_active=True).count()
        low_stock_count = inventory_qs.filter(
            product__reorder_level__gt=0,
            quantity_on_hand__lte=F("product__reorder_level")
        ).count()
        current_stock = (
            inventory_qs.aggregate(
                total=decimal_coalesce(
                    Sum("quantity_on_hand"),
                    max_digits=16,
                    decimal_places=2,
                )
            ).get("total")
            or Decimal("0")
        )

        activity = build_sales_activity(
            start=start_date,
            end=end_date,
            product=product,
            revenue_grouping=revenue_grouping,
        )
        activity_summary = activity["summary"]
        revenue_trend = [
            {
                "day": row["day"],
                "period_start": row["period_start"],
                "grouping": row["grouping"],
                "x_label": row["x_label"],
                "period_label": row["period_label"],
                "amount": row["sales_revenue"],
                "amount_minor": row["amount_minor"],
            }
            for row in activity["sales_over_time"]
        ]

        shrinkage_trend = list(
            StockTransaction.objects.filter(
                type=StockTransactionType.ADJUSTMENT,
                qty_delta__lt=0,
                created_at__range=[start_date, end_date],
            )
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(total=decimal_coalesce(Sum(F("qty_delta") * -1), max_digits=14, decimal_places=2))
            .order_by("day")
        )

        data = {
            "summary": {
                "total_products": total_products,
                "low_stock_count": low_stock_count,
                "current_stock": current_stock,
                "open_cashier_shifts": CashierShift.objects.filter(closed_at__isnull=True).count(),
                **activity_summary,
                "items_sold": activity_summary["units_sold"],
                "total_revenue": activity_summary["sales_revenue"],
                "total_revenue_30d": activity_summary["sales_revenue"],
            },
            "low_stock_products": list(
                inventory_qs.filter(
                    product__reorder_level__gt=0,
                    quantity_on_hand__lte=F("product__reorder_level")
                )
                .values(
                    "product_id",
                    "product__sku",
                    "product__name",
                    "quantity_on_hand",
                    "product__reorder_level",
                )[:25]
            ),
            "charts": {
                "revenue_trend": revenue_trend,
                "sales_over_time": activity["sales_over_time"],
                "best_selling_products": activity["best_selling_products"],
                "sales_by_cashier": activity["sales_by_cashier"],
                # Compatibility alias for older clients.
                "top_movers": [
                    {
                        "product__sku": row["sku"],
                        "product__name": row["name"],
                        "moved": row["net_units_sold"],
                    }
                    for row in activity["best_selling_products"]
                ],
                "shrinkage_trend": shrinkage_trend,
            },
            "filters": {
                "start_date": start_date.date().isoformat(),
                "end_date": end_date.date().isoformat(),
                "product_id": str(product.id) if product else None,
                "revenue_grouping": revenue_grouping,
            },
        }
        return Response(data)


class CashierAnalyticsView(APIView):
    permission_classes = [RequireAnyPermission]
    required_permissions = {"process_sale", "view_analytics"}

    def get(self, request):
        end = timezone.now()
        local_now = timezone.localtime(end)
        start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        start, end = resolve_date_window(request, default_start=start, default_end=end)

        from accounts.models import ROLE_PERMISSIONS
        user_perms = ROLE_PERMISSIONS.get(request.user.role, [])
        is_overview_user = "*" in user_perms or "view_analytics" in user_perms

        if is_overview_user:
            qs = Sale.objects.filter(created_at__range=[start, end])
            returns_qs = Return.objects.filter(created_at__range=[start, end])
        else:
            qs = Sale.objects.filter(cashier=request.user, created_at__range=[start, end])
            returns_qs = Return.objects.filter(cashier=request.user, created_at__range=[start, end])

        gross_sales_qs = qs.filter(status__in=[SaleStatus.PAID, SaleStatus.REFUNDED])

        sales_count = gross_sales_qs.count()
        gross_sales_total = (
            gross_sales_qs.aggregate(total=decimal_coalesce(Sum("paid_total"), max_digits=12, decimal_places=2))
            .get("total")
            or Decimal("0")
        )
        returns_count = returns_qs.count()
        returns_total = (
            returns_qs.aggregate(total=decimal_coalesce(Sum("refund_total"), max_digits=12, decimal_places=2))
            .get("total")
            or Decimal("0")
        )
        net_sales_total = gross_sales_total - returns_total

        throughput_map = defaultdict(lambda: {"count": 0, "amount": Decimal("0")})

        for row in (
            gross_sales_qs.annotate(hour=TruncHour("created_at"))
            .values("hour")
            .annotate(count=Count("id"), amount=decimal_coalesce(Sum("paid_total"), max_digits=12, decimal_places=2))
            .order_by("hour")
        ):
            throughput_map[row["hour"]]["count"] += row["count"] or 0
            throughput_map[row["hour"]]["amount"] += row["amount"] or Decimal("0")

        for row in (
            returns_qs.annotate(hour=TruncHour("created_at"))
            .values("hour")
            .annotate(amount=decimal_coalesce(Sum("refund_total"), max_digits=12, decimal_places=2))
            .order_by("hour")
        ):
            throughput_map[row["hour"]]["amount"] -= row["amount"] or Decimal("0")

        throughput = [
            {"hour": hour, "count": values["count"], "amount": values["amount"]}
            for hour, values in sorted(throughput_map.items(), key=lambda item: item[0])
        ]

        return Response(
            {
                "summary": {
                    "sales_count": sales_count,
                    "sales_total": net_sales_total,
                    "returns_count": returns_count,
                    "returns_total": returns_total,
                    "sales_count_today": sales_count,
                    "sales_total_today": net_sales_total,
                    "gross_sales_total_today": gross_sales_total,
                    "returns_count_today": returns_count,
                    "returns_total_today": returns_total,
                },
                "throughput": throughput,
                "filters": {
                    "start_date": start.date().isoformat(),
                    "end_date": end.date().isoformat(),
                },
            }
        )
