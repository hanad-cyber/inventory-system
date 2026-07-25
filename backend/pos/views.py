from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User, UserRole
from accounts.permissions import RequireCashierPosTerminalSession, RequirePermission, RequirePosTerminalSession
from accounts.pos_sessions import verify_manager_approval_pin
from django.utils import timezone
from pos.models import CashierShift, Sale
from pos.serializers import (
    CashierShiftSerializer,
    DiscountApprovalRequestSerializer,
    DiscountApprovalSerializer,
    ReturnCreateSerializer,
    ReturnSerializer,
    SaleCreateSerializer,
    SaleSerializer,
    ShiftCloseSerializer,
    ShiftOpenSerializer,
)
from pos.services import (
    close_shift,
    create_discount_approval,
    create_return,
    create_sale,
    get_current_shift,
    open_shift,
)


class ShiftOpenView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = ShiftOpenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shift = open_shift(cashier=request.user, opening_float=serializer.validated_data["opening_float"])
        return Response(CashierShiftSerializer(shift).data, status=status.HTTP_201_CREATED)


class ShiftCloseView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = ShiftCloseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shift = close_shift(cashier=request.user, counted_total=serializer.validated_data["counted_total"])
        return Response(CashierShiftSerializer(shift).data)


class SaleCreateView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = SaleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        idempotency_key = request.headers.get("X-Idempotency-Key", "")
        sale = create_sale(
            cashier=request.user,
            items_data=serializer.validated_data["items"],
            payments_data=serializer.validated_data["payments"],
            tax=serializer.validated_data.get("tax", 0),
            discount=serializer.validated_data.get("discount", 0),
            discount_approval_id=serializer.validated_data.get("discount_approval_id"),
            idempotency_key=idempotency_key or None,
        )
        return Response(SaleSerializer(sale).data, status=status.HTTP_201_CREATED)


class DiscountApprovalCreateView(APIView):
    """Let a manager approve one cashier's exact cart without sharing a reusable credential."""

    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    @method_decorator(ratelimit(key="ip", rate="10/m", method="POST", block=True))
    def post(self, request):
        serializer = DiscountApprovalRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        manager = (
            User.objects.filter(
                email__iexact=data["manager_email"].strip(),
                role=UserRole.MANAGER,
                is_active=True,
            )
            .only("id", "email", "role", "is_active", "approval_pin_hash")
            .first()
        )
        if manager is None or not verify_manager_approval_pin(manager, data["manager_pin"]):
            return Response({"detail": "Manager authorization failed."}, status=status.HTTP_403_FORBIDDEN)

        approval = create_discount_approval(
            cashier=request.user,
            approved_by=manager,
            items_data=data["items"],
            tax=data.get("tax", 0),
            discount=data["discount"],
            reason=data["reason"],
        )
        return Response(DiscountApprovalSerializer(approval).data, status=status.HTTP_201_CREATED)


class ReturnCreateView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = ReturnCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        sale = get_object_or_404(Sale, id=data["sale_id"])
        idempotency_key = request.headers.get("X-Idempotency-Key", "")

        return_record = create_return(
            cashier=request.user,
            sale=sale,
            reason=data["reason"],
            items_data=data["items"],
            idempotency_key=idempotency_key or None,
        )
        return Response(ReturnSerializer(return_record).data, status=status.HTTP_201_CREATED)


class ReceiptView(APIView):
    permission_classes = [RequirePermission, RequireCashierPosTerminalSession]
    required_permission = "view_receipts"

    def get(self, request, sale_id):
        sale = get_object_or_404(
            Sale.objects.select_related("cashier").prefetch_related("items__product", "payments"),
            id=sale_id,
        )
        return Response(SaleSerializer(sale).data)


class ShiftStatusView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def get(self, request):
        shift = get_current_shift(request.user)
        if shift is None:
            return Response({"shift_status": "closed", "shift": None})
        return Response({"shift_status": "open", "shift": CashierShiftSerializer(shift).data})


class ShiftSummaryView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_sales"

    def get(self, request):
        end = timezone.now()
        local_now = timezone.localtime(end)
        start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)

        shifts = (
            CashierShift.objects.filter(opened_at__gte=start)
            .select_related("cashier")
            .order_by("-opened_at")
        )

        results = []
        total_variance = 0
        open_shifts = 0

        for shift in shifts:
            if shift.closed_at is None:
                open_shifts += 1
            total_variance += float(shift.variance or 0)
            results.append(
                {
                    "id": str(shift.id),
                    "cashier_email": shift.cashier.email if shift.cashier else None,
                    "opened_at": shift.opened_at.isoformat() if shift.opened_at else None,
                    "closed_at": shift.closed_at.isoformat() if shift.closed_at else None,
                    "opening_float": str(shift.opening_float),
                    "expected_total": str(shift.expected_total),
                    "counted_total": str(shift.counted_total) if shift.counted_total is not None else None,
                    "variance": str(shift.variance),
                }
            )

        return Response(
            {
                "date": start.date().isoformat(),
                "shifts": results,
                "summary": {
                    "total_shifts": len(results),
                    "open_shifts": open_shifts,
                    "total_variance": str(total_variance),
                },
            }
        )
