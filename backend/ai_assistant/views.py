from datetime import timedelta
from decimal import Decimal

from django.db.models import Avg, Exists, F, OuterRef, Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import RequireAnyPermission, RequirePermission
from ai_assistant.models import AIRecommendation
from inventory.models import InventoryBalance, StockTransaction, StockTransactionType


class AIInsightsView(APIView):
    permission_classes = [RequireAnyPermission]
    required_permissions = {"view_dashboard", "view_inventory"}

    def get(self, request):
        horizon = timezone.now() - timedelta(days=30)

        low_stock = list(
            InventoryBalance.objects.select_related("product")
            .filter(
                product__reorder_level__gt=0,
                quantity_on_hand__lte=F("product__reorder_level"),
            )
            .values(
                "product_id",
                "product__sku",
                "product__name",
                "quantity_on_hand",
                "product__reorder_level",
            )[:25]
        )

        # ── PERFORMANCE FIX: Use optimized Exists() subquery instead of exclude() ──
        # Original .exclude() with reverse relation created O(n*m) complexity
        # Exists() allows database to use indexes efficiently with early termination
        recent_sales = StockTransaction.objects.filter(
            product=OuterRef("product"),
            type=StockTransactionType.SALE,
            created_at__gte=horizon,
        )
        dead_stock = list(
            InventoryBalance.objects.select_related("product")
            .filter(quantity_on_hand__gt=0)
            .annotate(has_recent_sales=Exists(recent_sales))
            .filter(has_recent_sales=False)
            .values("product_id", "product__sku", "product__name", "quantity_on_hand")[:25]
        )

        return Response({"low_stock": low_stock, "dead_stock": dead_stock})


class ReorderSuggestionView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_inventory"

    def post(self, request):
        days = int(request.data.get("days", 30))
        horizon = timezone.now() - timedelta(days=days)

        suggestions = []
        balances = InventoryBalance.objects.select_related("product").all()

        for balance in balances:
            product = balance.product
            if product.reorder_level <= 0:
                continue
            if balance.quantity_on_hand > product.reorder_level:
                continue

            # ── ALGORITHM FIX: Calculate velocity correctly ──
            # Sales have negative qty_delta, returns have positive
            # True velocity = (units_sold - units_returned) / days
            # Prevents over-ordering when returns exceed sales
            sales_data = StockTransaction.objects.filter(
                product=product,
                type=StockTransactionType.SALE,
                created_at__gte=horizon,
            ).aggregate(total=Sum("qty_delta"))["total"] or Decimal("0")
            units_sold = abs(sales_data)  # Sales are negative qty_delta

            returns_data = StockTransaction.objects.filter(
                product=product,
                type=StockTransactionType.RETURN,
                created_at__gte=horizon,
            ).aggregate(total=Sum("qty_delta"))["total"] or Decimal("0")
            units_returned = returns_data  # Returns are positive qty_delta

            # Net velocity cannot be negative (can't have negative demand)
            net_units = max(units_sold - units_returned, Decimal("0"))
            avg_daily_sales = net_units / Decimal(str(days))

            lead_time_days = Decimal("7")
            safety_stock = product.reorder_level
            suggested_qty = max((avg_daily_sales * lead_time_days) + safety_stock - balance.quantity_on_hand, Decimal("0"))

            payload = {
                "product_id": str(product.id),
                "sku": product.sku,
                "name": product.name,
                "current_qty": str(balance.quantity_on_hand),
                "reorder_level": str(product.reorder_level),
                "suggested_qty": str(suggested_qty.quantize(Decimal("0.01"))),
            }
            recommendation = AIRecommendation.objects.create(
                type="reorder",
                payload=payload,
                confidence=Decimal("0.78"),
            )
            suggestions.append({"id": str(recommendation.id), **payload, "confidence": str(recommendation.confidence)})

        return Response({"recommendations": suggestions}, status=status.HTTP_201_CREATED)


class AnomalyCheckView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_inventory"

    def post(self, request):
        horizon = timezone.now() - timedelta(days=30)

        movement_stats = (
            StockTransaction.objects.filter(type__in=[StockTransactionType.ISSUE, StockTransactionType.SALE], created_at__gte=horizon)
            .values("product_id", "product__sku", "product__name")
            .annotate(total_outbound=Sum("qty_delta"))
            .order_by("total_outbound")[:20]
        )

        anomalies = []
        for item in movement_stats:
            total_outbound = abs(item["total_outbound"] or 0)
            if total_outbound <= 0:
                continue
            confidence = Decimal("0.65") if total_outbound < 100 else Decimal("0.88")
            anomalies.append(
                {
                    "product_id": item["product_id"],
                    "sku": item["product__sku"],
                    "name": item["product__name"],
                    "signal": "unusual_outbound_velocity",
                    "score": str(confidence),
                }
            )

        return Response({"anomalies": anomalies})


class ReportQueryView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_reports"

    def post(self, request):
        query = (request.data.get("query") or "").lower()
        if not query.strip():
            return Response(
                {
                    "detail": "Please provide a query. Example: 'show stock on hand report'.",
                    "engine": "rules_v1",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        intent = "sales"
        endpoint = "/api/v1/reports/sales"
        reason = "Defaulted to sales report for broad business questions."

        if "stock" in query or "inventory" in query:
            intent = "stock_on_hand"
            endpoint = "/api/v1/reports/stock-on-hand"
            reason = "Matched stock or inventory keywords."
        elif "movement" in query or "issue" in query or "purchase" in query:
            intent = "movements"
            endpoint = "/api/v1/reports/movements"
            reason = "Matched movement, issue, or purchase keywords."
        elif "return" in query:
            intent = "returns"
            endpoint = "/api/v1/reports/returns"
            reason = "Matched return keyword."

        response = {
            "engine": "rules_v1",
            "intent": intent,
            "endpoint": endpoint,
            "query": query,
            "hint": f"Use {endpoint}?output=csv or ?output=pdf",
            "reason": reason,
        }
        return Response(response)
