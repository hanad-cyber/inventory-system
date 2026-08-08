from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from decimal import Decimal
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied

from accounts.models import ROLE_PERMISSIONS, UserRole

def _paginate(request, queryset, default_page_size=50, max_page_size=200):
    """Generic offset pagination helper for hand-written APIViews.

    Returns a dict with {count, page, page_size, total_pages, results(queryset-slice)}.
    The caller serializes results afterwards.
    """
    try:
        page_size = int(request.query_params.get("page_size", default_page_size))
    except (ValueError, TypeError):
        page_size = default_page_size
    page_size = min(max(page_size, 1), max_page_size)

    try:
        page = max(int(request.query_params.get("page", 1)), 1)
    except (ValueError, TypeError):
        page = 1

    total = queryset.count()
    total_pages = max(1, -(-total // page_size))  # ceiling division
    offset = (page - 1) * page_size
    results_qs = queryset[offset: offset + page_size]

    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "results_qs": results_qs,
    }

from accounts.permissions import RequireMethodPermission, RequirePermission
from inventory.models import (
    AdjustmentRequest,
    AuditEvent,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    StockTakeLine,
    StockTakeSession,
    StockTakeStatus,
    StockTransaction,
    StockTransactionType,
)
from inventory.serializers import (
    AdjustmentCreateSerializer,
    AdjustmentRequestSerializer,
    AdjustmentReviewSerializer,
    IssueSerializer,
    PurchaseOrderCreateSerializer,
    PurchaseOrderCancelSerializer,
    PurchaseOrderRejectSerializer,
    PurchaseOrderReceiveSerializer,
    PurchaseOrderSerializer,
    PurchaseSerializer,
    StockTakeLineUpsertSerializer,
    StockTakeSessionCreateSerializer,
    StockTakeSessionListSerializer,
    StockTakeSessionSerializer,
    StockTransactionSerializer,
)
from inventory.services import (
    apply_stock_movement,
    approve_adjustment_request,
    approve_purchase_order,
    cancel_purchase_order,
    complete_stock_take_session,
    create_direct_adjustment,
    create_adjustment_request,
    create_purchase_order,
    create_stock_take_session,
    delete_purchase_order,
    delete_purchase_order_line,
    delete_stock_take_line,
    get_product_or_404,
    receive_purchase_order,
    reject_purchase_order,
    reject_adjustment_request,
    request_stock_take_recount,
    submit_stock_take_for_review,
    submit_purchase_order,
    return_purchase_order_to_draft,
    update_purchase_order,
    upsert_stock_take_line,
)


def _stock_take_queryset():
    return StockTakeSession.objects.select_related("created_by", "completed_by", "reviewed_by").prefetch_related(
        "lines__product",
        "lines__counted_by",
    )


def _purchase_order_queryset():
    return PurchaseOrder.objects.select_related(
        "supplier",
        "created_by",
        "cancelled_by",
        "approved_by",
        "rejected_by",
    ).prefetch_related(
        "lines__product",
    )


def _require_purchase_order_draft_access(user, order):
    if user.role == UserRole.CLERK and order.created_by_id != user.id:
        raise PermissionDenied("Clerks can only change their own draft purchase orders.")


class TransactionListView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_inventory"

    def get(self, request):
        base_queryset = StockTransaction.objects.select_related("product", "performed_by", "approved_by")
        queryset = base_queryset

        tx_type = request.query_params.get("type")
        if tx_type:
            queryset = queryset.filter(type=tx_type)

        product_id = request.query_params.get("product_id")
        if product_id:
            queryset = queryset.filter(product_id=product_id)

        search = request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(Q(product__name__icontains=search) | Q(product__sku__icontains=search))

        type_group = request.query_params.get("type_group", "")
        type_filters = {
            "purchase": Q(type=StockTransactionType.PURCHASE, reference_type="purchase_order"),
            "sale": Q(type=StockTransactionType.SALE),
            "return": Q(type=StockTransactionType.RETURN),
            "manual_adjustment": (
                Q(type=StockTransactionType.ISSUE)
                | Q(type=StockTransactionType.PURCHASE, reference_type="purchase")
                | Q(type=StockTransactionType.ADJUSTMENT) & ~Q(reference_type="stock_take")
            ),
            "stock_take": Q(reference_type="stock_take"),
        }
        if type_group in type_filters:
            queryset = queryset.filter(type_filters[type_group])

        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        paged = _paginate(request, queryset, default_page_size=50)
        page_transactions = list(paged["results_qs"])
        self._attach_stock_snapshots(page_transactions)
        business_references = self._business_references(page_transactions)
        serializer = StockTransactionSerializer(
            page_transactions,
            many=True,
            context={"business_references": business_references},
        )
        today = timezone.localdate()
        summary = base_queryset.aggregate(
            total=Count("id"),
            today_count=Count("id", filter=Q(created_at__date=today)),
            units_in=Coalesce(Sum("qty_delta", filter=Q(created_at__date=today, qty_delta__gt=0)), Decimal("0")),
            units_out=Coalesce(Sum("qty_delta", filter=Q(created_at__date=today, qty_delta__lt=0)), Decimal("0")),
        )
        return Response({
            "count": paged["count"],
            "page": paged["page"],
            "page_size": paged["page_size"],
            "total_pages": paged["total_pages"],
            "results": serializer.data,
            "summary": {
                "total": summary["total"],
                "today_count": summary["today_count"],
                "units_in": summary["units_in"],
                "units_out": abs(summary["units_out"]),
            },
        })

    @staticmethod
    def _attach_stock_snapshots(page_transactions):
        product_ids = {tx.product_id for tx in page_transactions}
        if not product_ids:
            return
        from inventory.models import InventoryBalance

        current = dict(
            InventoryBalance.objects.filter(product_id__in=product_ids).values_list("product_id", "quantity_on_hand")
        )
        all_transactions = StockTransaction.objects.filter(product_id__in=product_ids).order_by("product_id", "created_at", "id")
        totals = {}
        for tx in all_transactions:
            totals[tx.product_id] = totals.get(tx.product_id, Decimal("0")) + tx.qty_delta
        running = {product_id: current.get(product_id, Decimal("0")) - totals.get(product_id, Decimal("0")) for product_id in product_ids}
        snapshots = {}
        for tx in all_transactions:
            previous = running[tx.product_id]
            new = previous + tx.qty_delta
            snapshots[tx.id] = (previous, new)
            running[tx.product_id] = new
        for tx in page_transactions:
            tx.previous_stock, tx.new_stock = snapshots.get(tx.id, (None, None))

    @staticmethod
    def _business_references(transactions):
        from pos.models import Return, Sale

        references = {}
        po_ids = {tx.reference_id for tx in transactions if tx.reference_type == "purchase_order" and tx.reference_id}
        sale_ids = {tx.reference_id for tx in transactions if tx.reference_type == "sale" and tx.reference_id}
        return_ids = {tx.reference_id for tx in transactions if tx.reference_type == "return" and tx.reference_id}
        stock_take_ids = {tx.reference_id for tx in transactions if tx.reference_type == "stock_take" and tx.reference_id}
        po_values = dict(PurchaseOrder.objects.filter(id__in=po_ids).values_list("id", "order_no"))
        sale_values = dict(Sale.objects.filter(id__in=sale_ids).values_list("id", "receipt_no"))
        return_values = dict(Return.objects.filter(id__in=return_ids).values_list("id", "sale__receipt_no"))
        stock_take_values = dict(StockTakeSession.objects.filter(id__in=stock_take_ids).values_list("id", "title"))
        for tx in transactions:
            value = None
            if tx.reference_type == "purchase_order": value = po_values.get(tx.reference_id)
            elif tx.reference_type == "sale": value = sale_values.get(tx.reference_id)
            elif tx.reference_type == "return": value = return_values.get(tx.reference_id)
            elif tx.reference_type == "stock_take": value = stock_take_values.get(tx.reference_id)
            elif tx.reference_id: value = str(tx.reference_id)
            references[str(tx.id)] = value
        return references


class PurchaseTransactionView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_inventory"

    def post(self, request):
        serializer = PurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        product = get_product_or_404(data["product_id"])
        tx = apply_stock_movement(
            product=product,
            qty_delta=data["qty"],
            movement_type=StockTransactionType.PURCHASE,
            performed_by=request.user,
            unit_cost=data["unit_cost"],
            reason=data.get("reason", ""),
            reference_note=data.get("reference_no", ""),
            reference_type="purchase",
        )

        return Response(StockTransactionSerializer(tx).data, status=status.HTTP_201_CREATED)


class IssueTransactionView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_inventory"

    def post(self, request):
        serializer = IssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        product = get_product_or_404(data["product_id"])
        tx = apply_stock_movement(
            product=product,
            qty_delta=-data["qty"],
            movement_type=StockTransactionType.ISSUE,
            performed_by=request.user,
            unit_cost=product.avg_cost,
            reason=data.get("reason", ""),
            reference_note=data.get("reference_no", ""),
            reference_type="issue",
        )

        return Response(StockTransactionSerializer(tx).data, status=status.HTTP_201_CREATED)


class AdjustmentRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = AdjustmentRequest.objects.select_related("product", "requested_by", "reviewed_by").all()
        permissions = ROLE_PERMISSIONS.get(request.user.role, [])
        if "*" not in permissions and "approve_adjustment" not in permissions:
            queryset = queryset.filter(requested_by=request.user)
        status_filter = request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        paged = _paginate(request, queryset, default_page_size=50)
        serializer = AdjustmentRequestSerializer(paged["results_qs"], many=True)
        return Response({
            "count": paged["count"],
            "page": paged["page"],
            "page_size": paged["page_size"],
            "total_pages": paged["total_pages"],
            "results": serializer.data,
        })

    def post(self, request):
        permissions = ROLE_PERMISSIONS.get(request.user.role, [])
        if "*" not in permissions and "create_adjustment" not in permissions:
            raise PermissionDenied("You cannot create manual adjustments.")
        serializer = AdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        product = get_product_or_404(data["product_id"])
        direct = bool(request.data.get("direct"))
        can_direct = "*" in permissions or "approve_adjustment" in permissions
        if direct and not can_direct:
            raise PermissionDenied("Only Managers and Admins can apply a direct adjustment.")
        adjustment = (create_direct_adjustment if direct else create_adjustment_request)(
            product=product, delta_qty=data["delta_qty"], reason=data["reason"],
            note=data.get("note", ""), performed_by=request.user,
        ) if direct else create_adjustment_request(
            product=product, delta_qty=data["delta_qty"], reason=data["reason"], note=data.get("note", ""), requested_by=request.user,
        )
        return Response(AdjustmentRequestSerializer(adjustment).data, status=status.HTTP_201_CREATED)


class AdjustmentApproveView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_adjustment"

    def post(self, request, adjustment_id):
        serializer = AdjustmentReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get("reason", "")

        adjustment = get_object_or_404(
            AdjustmentRequest.objects.select_related("product", "requested_by"), id=adjustment_id
        )
        adjustment = approve_adjustment_request(adjustment=adjustment, reviewed_by=request.user, reason=reason)
        return Response(AdjustmentRequestSerializer(adjustment).data)


class AdjustmentRejectView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_adjustment"

    def post(self, request, adjustment_id):
        serializer = AdjustmentReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get("reason", "")

        adjustment = get_object_or_404(
            AdjustmentRequest.objects.select_related("product", "requested_by"), id=adjustment_id
        )
        adjustment = reject_adjustment_request(adjustment=adjustment, reviewed_by=request.user, reason=reason)
        return Response(AdjustmentRequestSerializer(adjustment).data)


class PurchaseOrderCollectionView(APIView):
    permission_classes = [RequireMethodPermission]
    read_permission = "view_purchase_orders"
    write_permission = "create_purchase_order"

    def get(self, request):
        if request.query_params.get("approval_queue") == "1":
            user_permissions = ROLE_PERMISSIONS.get(request.user.role, [])
            if "*" not in user_permissions and "approve_purchase_order" not in user_permissions:
                raise PermissionDenied("Only Managers and Admins can view purchase-order approvals.")
        queryset = _purchase_order_queryset()
        status_filter = request.query_params.get("status", "active")
        if status_filter == "active":
            queryset = queryset.exclude(status=PurchaseOrderStatus.CANCELLED)
        elif status_filter and status_filter != "all":
            queryset = queryset.filter(status=status_filter)

        query = request.query_params.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(order_no__icontains=query)
                | Q(supplier__name__icontains=query)
                | Q(lines__product__sku__icontains=query)
                | Q(lines__product__name__icontains=query)
            ).distinct()

        paged = _paginate(request, queryset, default_page_size=50)
        serializer = PurchaseOrderSerializer(paged["results_qs"], many=True)
        summary = PurchaseOrder.objects.aggregate(
            all=Count("id"),
            cancelled=Count(
                "id",
                filter=Q(status=PurchaseOrderStatus.CANCELLED),
            ),
            draft=Count("id", filter=Q(status=PurchaseOrderStatus.DRAFT)),
            pending_approval=Count("id", filter=Q(status=PurchaseOrderStatus.PENDING_APPROVAL)),
            rejected=Count("id", filter=Q(status=PurchaseOrderStatus.REJECTED)),
            ordered=Count("id", filter=Q(status=PurchaseOrderStatus.ORDERED)),
            partially_received=Count(
                "id",
                filter=Q(status=PurchaseOrderStatus.PARTIALLY_RECEIVED),
            ),
            received=Count("id", filter=Q(status=PurchaseOrderStatus.RECEIVED)),
        )
        return Response({
            "count": paged["count"],
            "page": paged["page"],
            "page_size": paged["page_size"],
            "total_pages": paged["total_pages"],
            "results": serializer.data,
            "summary": summary,
        })

    def post(self, request):
        serializer = PurchaseOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        supplier = data["supplier_id"]
        lines_data = []
        for line in data["lines"]:
            product = line["product_id"]
            lines_data.append(
                {
                    "product": product,
                    "qty_ordered": line["qty_ordered"],
                    "unit_cost": line["unit_cost"],
                }
            )

        order = create_purchase_order(
            supplier=supplier,
            expected_at=data["expected_at"],
            notes=data.get("notes", ""),
            lines_data=lines_data,
            created_by=request.user,
        )
        order = _purchase_order_queryset().get(id=order.id)
        return Response(PurchaseOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class PurchaseOrderDetailView(APIView):
    permission_classes = [RequireMethodPermission]
    read_permission = "view_purchase_orders"
    write_permission = "create_purchase_order"

    def get(self, request, order_id):
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)

    def put(self, request, order_id):
        serializer = PurchaseOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = get_object_or_404(PurchaseOrder, id=order_id)
        _require_purchase_order_draft_access(request.user, order)
        update_purchase_order(
            order=order,
            supplier=data["supplier_id"],
            expected_at=data["expected_at"],
            notes=data.get("notes", ""),
            lines_data=[
                {
                    "product": line["product_id"],
                    "qty_ordered": line["qty_ordered"],
                    "unit_cost": line["unit_cost"],
                }
                for line in data["lines"]
            ],
            updated_by=request.user,
        )
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)

    def patch(self, request, order_id):
        return self.put(request, order_id)

    def delete(self, request, order_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        _require_purchase_order_draft_access(request.user, order)
        delete_purchase_order(order=order, deleted_by=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PurchaseOrderSubmitView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "create_purchase_order"

    def post(self, request, order_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        _require_purchase_order_draft_access(request.user, order)
        submit_purchase_order(
            order=order,
            submitted_by=request.user,
            approve_directly=request.user.role in {UserRole.MANAGER, UserRole.ADMIN},
        )
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class PurchaseOrderCancelView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "cancel_purchase_order"

    def post(self, request, order_id):
        serializer = PurchaseOrderCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = get_object_or_404(PurchaseOrder, id=order_id)
        cancel_purchase_order(
            order=order,
            cancelled_by=request.user,
            reason=serializer.validated_data["reason"],
        )
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class PurchaseOrderReceiveView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "receive_purchase_order"

    def post(self, request, order_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        serializer = PurchaseOrderReceiveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        receive_purchase_order(
            order=order,
            receipt_lines=serializer.validated_data["lines"],
            received_by=request.user,
            idempotency_key=serializer.validated_data["idempotency_key"],
        )
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class PurchaseOrderLineDeleteView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "create_purchase_order"

    def delete(self, request, order_id, line_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        _require_purchase_order_draft_access(request.user, order)
        line = get_object_or_404(PurchaseOrderLine, id=line_id, order=order)
        delete_purchase_order_line(
            order=order,
            line=line,
            deleted_by=request.user,
        )
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class PurchaseOrderApproveView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_purchase_order"

    def post(self, request, order_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        approve_purchase_order(order=order, approved_by=request.user)
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class PurchaseOrderRejectView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "approve_purchase_order"

    def post(self, request, order_id):
        serializer = PurchaseOrderRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = get_object_or_404(PurchaseOrder, id=order_id)
        reject_purchase_order(order=order, rejected_by=request.user, reason=serializer.validated_data["reason"])
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class PurchaseOrderReturnToDraftView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "create_purchase_order"

    def post(self, request, order_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        _require_purchase_order_draft_access(request.user, order)
        return_purchase_order_to_draft(order=order, returned_by=request.user)
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class StockTakeSessionCollectionView(APIView):
    permission_classes = [RequireMethodPermission]
    read_permission = "view_inventory"
    write_permission = "manage_stock_take"

    def get(self, request):
        queryset = _stock_take_queryset()

        status_filter = request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        query = request.query_params.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query)
                | Q(notes__icontains=query)
                | Q(created_by__email__icontains=query)
            )

        paged = _paginate(request, queryset, default_page_size=50)
        serializer = StockTakeSessionListSerializer(paged["results_qs"], many=True)
        return Response({
            "count": paged["count"],
            "page": paged["page"],
            "page_size": paged["page_size"],
            "total_pages": paged["total_pages"],
            "results": serializer.data,
        })

    def post(self, request):
        serializer = StockTakeSessionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        session = create_stock_take_session(
            title=data["title"],
            notes=data.get("notes", ""),
            created_by=request.user,
        )
        session = _stock_take_queryset().get(id=session.id)
        return Response(StockTakeSessionSerializer(session).data, status=status.HTTP_201_CREATED)


class StockTakeSessionDetailView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_inventory"

    def get(self, request, session_id):
        session = get_object_or_404(_stock_take_queryset(), id=session_id)
        return Response(StockTakeSessionSerializer(session).data)


class StockTakeLineView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_stock_take"

    def post(self, request, session_id):
        session = get_object_or_404(StockTakeSession, id=session_id)
        serializer = StockTakeLineUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        product = get_product_or_404(data["product_id"])
        upsert_stock_take_line(
            session=session,
            product=product,
            counted_qty=data["counted_qty"],
            notes=data.get("notes", ""),
            counted_by=request.user,
        )

        session = get_object_or_404(_stock_take_queryset(), id=session_id)
        return Response(StockTakeSessionSerializer(session).data)


class StockTakeLineDeleteView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_stock_take"

    def delete(self, request, session_id, line_id):
        session = get_object_or_404(StockTakeSession, id=session_id)
        line = get_object_or_404(StockTakeLine.objects.select_related("product", "session"), id=line_id, session=session)
        delete_stock_take_line(session=session, line=line, deleted_by=request.user)

        session = get_object_or_404(_stock_take_queryset(), id=session_id)
        return Response(StockTakeSessionSerializer(session).data)


class StockTakeCompleteView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "complete_stock_take"

    def post(self, request, session_id):
        session = get_object_or_404(StockTakeSession, id=session_id)
        complete_stock_take_session(session=session, completed_by=request.user)

        session = get_object_or_404(_stock_take_queryset(), id=session_id)
        return Response(StockTakeSessionSerializer(session).data)


class StockTakeSubmitView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_stock_take"

    def post(self, request, session_id):
        session = get_object_or_404(StockTakeSession, id=session_id)
        if request.user.role == UserRole.CLERK and session.created_by_id != request.user.id:
            raise PermissionDenied("You can submit only your own stock take.")
        submit_stock_take_for_review(session=session, submitted_by=request.user)
        return Response(StockTakeSessionSerializer(get_object_or_404(_stock_take_queryset(), id=session_id)).data)


class StockTakeRecountView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "complete_stock_take"

    def post(self, request, session_id):
        session = get_object_or_404(StockTakeSession, id=session_id)
        request_stock_take_recount(session=session, reviewed_by=request.user, reason=request.data.get("reason", ""))
        return Response(StockTakeSessionSerializer(get_object_or_404(_stock_take_queryset(), id=session_id)).data)


class AuditTrailView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_system"

    def get(self, request):
        queryset = AuditEvent.objects.select_related("actor").order_by("-created_at")

        q = request.query_params.get("q", "").strip()
        if q:
            queryset = queryset.filter(
                Q(event_type__icontains=q)
                | Q(entity_type__icontains=q)
                | Q(actor__email__icontains=q)
            )

        event_type = request.query_params.get("event_type", "").strip()
        if event_type:
            queryset = queryset.filter(event_type=event_type)

        paged = _paginate(request, queryset, default_page_size=50, max_page_size=100)

        results = []
        for event in paged["results_qs"]:
            results.append(
                {
                    "id": str(event.id),
                    "actor_email": event.actor.email if event.actor else None,
                    "actor_role": event.actor.role if event.actor else None,
                    "event_type": event.event_type,
                    "entity_type": event.entity_type,
                    "entity_id": str(event.entity_id) if event.entity_id else None,
                    "metadata": event.metadata,
                    "created_at": event.created_at.isoformat(),
                }
            )

        return Response({
            "count": paged["count"],
            "page": paged["page"],
            "page_size": paged["page_size"],
            "total_pages": paged["total_pages"],
            "results": results,
        })
