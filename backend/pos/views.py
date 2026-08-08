from django.shortcuts import get_object_or_404
from django.db.models import Q
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import UserRole
from accounts.permissions import RequireCashierPosTerminalSession, RequirePermission, RequirePosTerminalSession
from django.utils import timezone
from pos.models import CashierShift, Sale, SaleStatus
from pos.serializers import (
    CashierShiftSerializer,
    DiscountRequestCreateSerializer,
    DiscountRequestApplySerializer,
    DiscountRequestApprovalSerializer,
    DiscountRequestRejectSerializer,
    DiscountRequestSerializer,
    ReturnCreateSerializer,
    ExchangeCreateSerializer,
    ReturnSerializer,
    ReturnExchangeRequestRejectSerializer,
    ReturnExchangeRequestSerializer,
    SaleCreateSerializer,
    SaleSerializer,
    ShiftCloseSerializer,
    ShiftOpenSerializer,
)
from pos.services import (
    close_shift,
    apply_discount_request,
    cancel_discount_request,
    create_discount_request,
    create_return,
    create_exchange,
    complete_return_exchange_request,
    create_return_exchange_request,
    create_sale,
    get_current_shift,
    get_discount_request,
    get_discount_request_for_approval,
    list_pending_discount_requests_for_approval,
    list_pending_return_exchange_requests,
    open_shift,
    review_discount_request,
    review_return_exchange_request,
    get_return_exchange_request,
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
            discount=serializer.validated_data.get("discount", 0),
            discount_approval_id=serializer.validated_data.get("discount_approval_id"),
            discount_request_id=serializer.validated_data.get("discount_request_id"),
            pos_session=request.pos_session,
            idempotency_key=idempotency_key or None,
            customer_phone=serializer.validated_data.get("customer_phone", ""),
        )
        return Response(SaleSerializer(sale).data, status=status.HTTP_201_CREATED)


class DiscountRequestCreateView(APIView):
    """Create one cashier-owned, pending discount request for an exact cart."""

    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = DiscountRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        discount_request, created = create_discount_request(
            cashier=request.user,
            pos_session=request.pos_session,
            items_data=data["items"],
            requested_discount=data["requested_discount"],
            reason=data["reason"],
        )
        return Response(
            DiscountRequestSerializer(discount_request).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class DiscountRequestDetailView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def get(self, request, request_id):
        discount_request = get_discount_request(cashier=request.user, discount_request_id=request_id)
        return Response(DiscountRequestSerializer(discount_request).data)


class DiscountRequestCancelView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request, request_id):
        discount_request = cancel_discount_request(cashier=request.user, discount_request_id=request_id)
        return Response(DiscountRequestSerializer(discount_request).data)


class DiscountRequestApplyView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request, request_id):
        serializer = DiscountRequestApplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        discount_request = apply_discount_request(
            cashier=request.user,
            pos_session=request.pos_session,
            discount_request_id=request_id,
            items_data=serializer.validated_data["items"],
        )
        return Response(DiscountRequestSerializer(discount_request).data)


class DiscountRequestApprovalListView(APIView):
    """Compact manager/admin queue of actionable discount requests."""

    permission_classes = [RequirePermission]
    required_permission = "approve_discount"

    def get(self, request):
        discount_requests = list_pending_discount_requests_for_approval()
        return Response(
            {
                "count": discount_requests.count(),
                "results": DiscountRequestApprovalSerializer(discount_requests, many=True).data,
            }
        )


class DiscountRequestApprovalDetailView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_discount"

    def get(self, request, request_id):
        discount_request = get_discount_request_for_approval(discount_request_id=request_id)
        return Response(DiscountRequestApprovalSerializer(discount_request).data)


class DiscountRequestApproveView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_discount"

    def post(self, request, request_id):
        discount_request = review_discount_request(
            reviewer=request.user,
            discount_request_id=request_id,
            approve=True,
        )
        return Response(DiscountRequestApprovalSerializer(discount_request).data)


class DiscountRequestRejectView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_discount"

    def post(self, request, request_id):
        serializer = DiscountRequestRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        discount_request = review_discount_request(
            reviewer=request.user,
            discount_request_id=request_id,
            approve=False,
            rejection_reason=serializer.validated_data.get("rejection_reason", ""),
        )
        return Response(DiscountRequestApprovalSerializer(discount_request).data)


class ReturnCreateView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = ReturnCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        sale = get_object_or_404(Sale, id=data["sale_id"])
        idempotency_key = request.headers.get("X-Idempotency-Key", "")

        # Keep the legacy refund endpoint subject to the same deadline and
        # approval rules as the cashier's Return / Exchange modal.
        return_record, _, _ = create_exchange(
            cashier=request.user,
            sale=sale,
            reason=data["reason"],
            items_data=data["items"],
            replacement_items=[],
            condition="sellable",
            receipt_confirmed=True,
            idempotency_key=idempotency_key or None,
        )
        return Response(ReturnSerializer(return_record).data, status=status.HTTP_201_CREATED)


class ExchangeCreateView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = ExchangeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sale = get_object_or_404(Sale, id=data["sale_id"])
        return_record, replacement_sale, deadline = create_exchange(
            cashier=request.user, sale=sale, reason=data["reason"], items_data=data["items"],
            replacement_items=data.get("replacement_items", []), condition=data["condition"],
            receipt_confirmed=data.get("receipt_confirmed", True), idempotency_key=request.headers.get("X-Idempotency-Key") or None,
        )
        return Response({"return": ReturnSerializer(return_record).data, "replacement_sale": SaleSerializer(replacement_sale).data if replacement_sale else None, "return_deadline": deadline.isoformat()}, status=status.HTTP_201_CREATED)


class ReturnExchangeRequestCreateView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request):
        serializer = ExchangeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        approval_request = create_return_exchange_request(
            cashier=request.user,
            sale=get_object_or_404(Sale, id=data["sale_id"]),
            reason=data["reason"],
            items_data=data["items"],
            replacement_items=data.get("replacement_items", []),
            condition=data["condition"],
            receipt_confirmed=data.get("receipt_confirmed", True),
        )
        return Response(ReturnExchangeRequestSerializer(approval_request).data, status=status.HTTP_201_CREATED)


class ReturnExchangeRequestDetailView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def get(self, request, request_id):
        return Response(ReturnExchangeRequestSerializer(get_return_exchange_request(cashier=request.user, request_id=request_id)).data)


class ReturnExchangeRequestCompleteView(APIView):
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def post(self, request, request_id):
        return_record, replacement_sale, deadline = complete_return_exchange_request(
            cashier=request.user, request_id=request_id, idempotency_key=request.headers.get("X-Idempotency-Key") or None,
        )
        return Response({"return": ReturnSerializer(return_record).data, "replacement_sale": SaleSerializer(replacement_sale).data if replacement_sale else None, "return_deadline": deadline.isoformat()}, status=status.HTTP_201_CREATED)


class ReturnExchangeRequestApprovalListView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_discount"

    def get(self, request):
        requests = list_pending_return_exchange_requests()
        return Response({"count": requests.count(), "results": ReturnExchangeRequestSerializer(requests, many=True).data})


class ReturnExchangeRequestApproveView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_discount"

    def post(self, request, request_id):
        reviewed = review_return_exchange_request(reviewer=request.user, request_id=request_id, approve=True)
        return Response(ReturnExchangeRequestSerializer(reviewed).data)


class ReturnExchangeRequestRejectView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_discount"

    def post(self, request, request_id):
        serializer = ReturnExchangeRequestRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reviewed = review_return_exchange_request(
            reviewer=request.user, request_id=request_id, approve=False,
            rejection_reason=serializer.validated_data.get("rejection_reason", ""),
        )
        return Response(ReturnExchangeRequestSerializer(reviewed).data)


class ReceiptView(APIView):
    permission_classes = [RequirePermission, RequireCashierPosTerminalSession]
    required_permission = "view_receipts"

    def get(self, request, sale_id):
        sale = get_object_or_404(
            Sale.objects.select_related("cashier").prefetch_related("items__product", "payments"),
            id=sale_id,
        )
        return Response(SaleSerializer(sale).data)


class SaleLookupView(APIView):
    """Small POS lookup for receipt/phone return and exchange workflows."""
    permission_classes = [RequirePermission, RequirePosTerminalSession]
    required_permission = "process_sale"

    def get(self, request):
        query = request.query_params.get("q", "").strip()
        if len(query) < 2:
            return Response({"results": []})
        sales = Sale.objects.filter(status=SaleStatus.PAID)
        sales = sales.filter(Q(receipt_no__icontains=query) | Q(customer_phone__icontains=query)).select_related("cashier").prefetch_related("items__product").order_by("-created_at")[:10]
        return Response({"results": SaleSerializer(sales, many=True).data})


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
