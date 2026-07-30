from django.db.models import Count, Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from django.shortcuts import get_object_or_404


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
    cancel_purchase_order,
    complete_stock_take_session,
    create_adjustment_request,
    create_purchase_order,
    create_stock_take_session,
    delete_purchase_order,
    delete_purchase_order_line,
    delete_stock_take_line,
    get_product_or_404,
    receive_purchase_order,
    reject_adjustment_request,
    submit_purchase_order,
    update_purchase_order,
    upsert_stock_take_line,
)


def _stock_take_queryset():
    return StockTakeSession.objects.select_related("created_by", "completed_by").prefetch_related(
        "lines__product",
        "lines__counted_by",
    )


def _purchase_order_queryset():
    return PurchaseOrder.objects.select_related(
        "supplier",
        "created_by",
        "cancelled_by",
    ).prefetch_related(
        "lines__product",
    )


class TransactionListView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_inventory"

    def get(self, request):
        queryset = StockTransaction.objects.select_related("product", "performed_by", "approved_by")

        tx_type = request.query_params.get("type")
        if tx_type:
            queryset = queryset.filter(type=tx_type)

        product_id = request.query_params.get("product_id")
        if product_id:
            queryset = queryset.filter(product_id=product_id)

        paged = _paginate(request, queryset, default_page_size=50)
        serializer = StockTransactionSerializer(paged["results_qs"], many=True)
        return Response({
            "count": paged["count"],
            "page": paged["page"],
            "page_size": paged["page_size"],
            "total_pages": paged["total_pages"],
            "results": serializer.data,
        })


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
            reason=data.get("reason", ""),
            reference_type="issue",
        )

        return Response(StockTransactionSerializer(tx).data, status=status.HTTP_201_CREATED)


class AdjustmentRequestView(APIView):
    permission_classes = [RequireMethodPermission]
    read_permission = "view_inventory"
    write_permission = "manage_inventory"

    def get(self, request):
        queryset = AdjustmentRequest.objects.select_related("product", "requested_by", "reviewed_by").all()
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
        serializer = AdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        product = get_product_or_404(data["product_id"])
        adjustment = create_adjustment_request(
            product=product,
            delta_qty=data["delta_qty"],
            reason=data["reason"],
            requested_by=request.user,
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
    read_permission = "view_inventory"
    write_permission = "manage_inventory"

    def get(self, request):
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
    read_permission = "view_inventory"
    write_permission = "manage_inventory"

    def get(self, request, order_id):
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)

    def put(self, request, order_id):
        serializer = PurchaseOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = get_object_or_404(PurchaseOrder, id=order_id)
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
        delete_purchase_order(order=order, deleted_by=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PurchaseOrderSubmitView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_inventory"

    def post(self, request, order_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        submit_purchase_order(order=order, submitted_by=request.user)
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class PurchaseOrderCancelView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_inventory"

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
    required_permission = "manage_inventory"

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
    required_permission = "manage_inventory"

    def delete(self, request, order_id, line_id):
        order = get_object_or_404(PurchaseOrder, id=order_id)
        line = get_object_or_404(PurchaseOrderLine, id=line_id, order=order)
        delete_purchase_order_line(
            order=order,
            line=line,
            deleted_by=request.user,
        )
        order = get_object_or_404(_purchase_order_queryset(), id=order_id)
        return Response(PurchaseOrderSerializer(order).data)


class StockTakeSessionCollectionView(APIView):
    permission_classes = [RequireMethodPermission]
    read_permission = "view_inventory"
    write_permission = "manage_inventory"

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
    required_permission = "manage_inventory"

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
    required_permission = "manage_inventory"

    def delete(self, request, session_id, line_id):
        session = get_object_or_404(StockTakeSession, id=session_id)
        line = get_object_or_404(StockTakeLine.objects.select_related("product", "session"), id=line_id, session=session)
        delete_stock_take_line(session=session, line=line, deleted_by=request.user)

        session = get_object_or_404(_stock_take_queryset(), id=session_id)
        return Response(StockTakeSessionSerializer(session).data)


class StockTakeCompleteView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_inventory"

    def post(self, request, session_id):
        session = get_object_or_404(StockTakeSession, id=session_id)
        complete_stock_take_session(session=session, completed_by=request.user)

        session = get_object_or_404(_stock_take_queryset(), id=session_id)
        return Response(StockTakeSessionSerializer(session).data)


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
