from decimal import Decimal
from django.db import IntegrityError, models, transaction
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework import exceptions

from catalog.models import Product
from accounts.models import User, UserRole
from inventory.models import (
    AdjustmentRequest,
    AdjustmentStatus,
    AuditEvent,
    InventoryBalance,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderReceipt,
    PurchaseOrderSequence,
    PurchaseOrderStatus,
    PurchaseOrderNotification,
    StockTakeLine,
    StockTakeSession,
    StockTakeStatus,
    StockTransaction,
    StockTransactionType,
)


def _is_whole_number(value):
    return Decimal(value) == Decimal(value).to_integral_value()


def _next_purchase_order_no():
    year = timezone.localdate().year
    try:
        sequence = PurchaseOrderSequence.objects.select_for_update().get(year=year)
    except PurchaseOrderSequence.DoesNotExist:
        try:
            with transaction.atomic():
                PurchaseOrderSequence.objects.create(year=year, next_number=2)
            number = 1
        except IntegrityError:
            sequence = PurchaseOrderSequence.objects.select_for_update().get(year=year)
            number = sequence.next_number
            sequence.next_number += 1
            sequence.save(update_fields=["next_number"])
    else:
        number = sequence.next_number
        sequence.next_number += 1
        sequence.save(update_fields=["next_number"])

    candidate = f"PO-{year}-{number:04d}"
    while PurchaseOrder.objects.filter(order_no=candidate).exists():
        number += 1
        candidate = f"PO-{year}-{number:04d}"
        PurchaseOrderSequence.objects.filter(year=year).update(next_number=number + 1)
    return candidate


def log_audit(actor, event_type, entity_type, entity_id=None, metadata=None):
    AuditEvent.objects.create(
        actor=actor,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata=metadata or {},
    )


@transaction.atomic
def apply_stock_movement(
    *,
    product,
    qty_delta,
    movement_type,
    performed_by,
    unit_cost=None,
    reason="",
    reference_note="",
    reference_type="",
    reference_id=None,
    approved_by=None,
    allow_negative=False,
):
    # Lock fresh product and balance data so simultaneous receipts use current stock and cost.
    product = Product.objects.select_for_update().get(pk=product.pk)

    if product.requires_serial_number and not _is_whole_number(qty_delta):
        raise exceptions.ValidationError({"detail": f"{product.sku} requires whole-number stock movements."})

    balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
        product=product,
        defaults={"quantity_on_hand": Decimal("0")},
    )

    new_qty = balance.quantity_on_hand + qty_delta
    if new_qty < 0 and qty_delta < 0 and not allow_negative:
        raise exceptions.ValidationError({"detail": "Insufficient stock. Operation would result in negative quantity."})

    if movement_type == StockTransactionType.PURCHASE and unit_cost is not None and qty_delta > 0:
        current_qty = balance.quantity_on_hand
        current_cost = product.avg_cost
        if current_qty <= 0:
            product.avg_cost = unit_cost
        else:
            total_current = current_qty * current_cost
            total_new = qty_delta * unit_cost
            product.avg_cost = (total_current + total_new) / (current_qty + qty_delta)
        product.save(update_fields=["avg_cost", "updated_at"])

    balance.quantity_on_hand = new_qty
    balance.save(update_fields=["quantity_on_hand", "updated_at"])

    tx = StockTransaction.objects.create(
        product=product,
        type=movement_type,
        qty_delta=qty_delta,
        unit_cost=unit_cost,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason,
        reference_note=reference_note,
        performed_by=performed_by,
        approved_by=approved_by,
    )

    log_audit(
        performed_by,
        f"stock_{movement_type}",
        "StockTransaction",
        tx.id,
        {
            "product_id": str(product.id),
            "qty_delta": str(qty_delta),
            "reference_type": reference_type,
            "reference_id": str(reference_id) if reference_id else None,
        },
    )

    return tx


@transaction.atomic
def create_adjustment_request(*, product, delta_qty, reason, note="", requested_by):
    adjustment = AdjustmentRequest.objects.create(
        product=product,
        delta_qty=delta_qty,
        reason=reason,
        note=note.strip(),
        requested_by=requested_by,
        status=AdjustmentStatus.PENDING,
    )
    log_audit(
        requested_by,
        "adjustment_requested",
        "AdjustmentRequest",
        adjustment.id,
        {"product_id": str(product.id), "delta_qty": str(delta_qty)},
    )
    return adjustment


@transaction.atomic
def create_direct_adjustment(*, product, delta_qty, reason, note, performed_by):
    """Managers/Admins may correct stock immediately; the transaction remains auditable."""
    adjustment = AdjustmentRequest.objects.create(
        product=product, delta_qty=delta_qty, reason=reason, note=note.strip(),
        requested_by=performed_by, reviewed_by=performed_by, reviewed_at=timezone.now(),
        review_note="Direct adjustment", status=AdjustmentStatus.APPROVED,
    )
    apply_stock_movement(
        product=product, qty_delta=delta_qty, movement_type=StockTransactionType.ADJUSTMENT,
        performed_by=performed_by, approved_by=performed_by, reason=reason,
        reference_note=note.strip(), reference_type="adjustment", reference_id=adjustment.id,
    )
    log_audit(performed_by, "adjustment_directly_applied", "AdjustmentRequest", adjustment.id,
              {"product_id": str(product.id), "delta_qty": str(delta_qty)})
    return adjustment


def _validate_purchase_order_fields(*, supplier, lines_data, expected_at, notes):
    if not supplier.is_active:
        raise exceptions.ValidationError({"supplier_id": "Select an active supplier."})
    if expected_at is None:
        raise exceptions.ValidationError(
            {"expected_at": "Select an expected delivery date."}
        )
    if expected_at < timezone.localdate():
        raise exceptions.ValidationError(
            {"expected_at": "Expected Date cannot be before the order date."}
        )
    if len(notes) > 500:
        raise exceptions.ValidationError(
            {"notes": "Notes must be 500 characters or fewer."}
        )
    if not lines_data:
        raise exceptions.ValidationError(
            {"lines": "Add at least one product before creating the order."}
        )

    seen_products = set()
    for line_data in lines_data:
        product = line_data["product"]
        qty_ordered = line_data["qty_ordered"]
        unit_cost = line_data["unit_cost"]
        if product.id in seen_products:
            raise exceptions.ValidationError(
                {"lines": "The same product cannot appear twice in one order."}
            )
        if not product.is_active:
            raise exceptions.ValidationError(
                {"lines": f"Product {product.sku} is inactive."}
            )
        if qty_ordered <= 0 or not _is_whole_number(qty_ordered):
            raise exceptions.ValidationError(
                {"lines": "Quantity must be a whole number greater than zero."}
            )
        if unit_cost <= 0:
            raise exceptions.ValidationError(
                {"lines": "Unit Cost must be greater than zero."}
            )
        seen_products.add(product.id)


@transaction.atomic
def create_purchase_order(*, supplier, lines_data, created_by, expected_at, notes=""):
    _validate_purchase_order_fields(
        supplier=supplier,
        lines_data=lines_data,
        expected_at=expected_at,
        notes=notes,
    )

    order = PurchaseOrder.objects.create(
        order_no=_next_purchase_order_no(),
        supplier=supplier,
        expected_at=expected_at,
        notes=notes,
        created_by=created_by,
        status=PurchaseOrderStatus.DRAFT,
    )

    for line_data in lines_data:
        PurchaseOrderLine.objects.create(
            order=order,
            product=line_data["product"],
            qty_ordered=line_data["qty_ordered"],
            unit_cost=line_data["unit_cost"],
        )

    log_audit(
        created_by,
        "purchase_order_created",
        "PurchaseOrder",
        order.id,
        {
            "order_no": order.order_no,
            "supplier_id": str(supplier.id),
            "line_count": len(lines_data),
        },
    )
    return order


@transaction.atomic
def update_purchase_order(
    *,
    order,
    supplier,
    lines_data,
    updated_by,
    expected_at,
    notes="",
):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    if order.status != PurchaseOrderStatus.DRAFT:
        raise exceptions.ValidationError(
            {"detail": "Only draft purchase orders can be edited."}
        )

    _validate_purchase_order_fields(
        supplier=supplier,
        lines_data=lines_data,
        expected_at=expected_at,
        notes=notes,
    )

    order.supplier = supplier
    order.expected_at = expected_at
    order.notes = notes
    order.save(update_fields=["supplier", "expected_at", "notes", "updated_at"])

    order.lines.all().delete()
    PurchaseOrderLine.objects.bulk_create(
        [
            PurchaseOrderLine(
                order=order,
                product=line_data["product"],
                qty_ordered=line_data["qty_ordered"],
                unit_cost=line_data["unit_cost"],
            )
            for line_data in lines_data
        ]
    )

    log_audit(
        updated_by,
        "purchase_order_updated",
        "PurchaseOrder",
        order.id,
        {
            "order_no": order.order_no,
            "supplier_id": str(supplier.id),
            "line_count": len(lines_data),
        },
    )
    return order


@transaction.atomic
def submit_purchase_order(*, order, submitted_by, approve_directly=False):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    if order.status != PurchaseOrderStatus.DRAFT:
        raise exceptions.ValidationError({"detail": "Only draft purchase orders can be submitted."})
    if not order.lines.exists():
        raise exceptions.ValidationError(
            {"detail": "Add at least one product before submitting the order."}
        )
    if not order.supplier.is_active:
        raise exceptions.ValidationError({"detail": "The supplier is inactive."})
    if order.expected_at is None or order.expected_at < order.created_at.date():
        raise exceptions.ValidationError(
            {"detail": "A valid expected delivery date is required."}
        )
    for line in order.lines.select_related("product"):
        if not line.product.is_active:
            raise exceptions.ValidationError(
                {"detail": f"Product {line.product.sku} is inactive."}
            )
        if (
            line.qty_ordered <= 0
            or not _is_whole_number(line.qty_ordered)
            or line.unit_cost <= 0
        ):
            raise exceptions.ValidationError(
                {"detail": "Every order item must have a valid quantity and unit cost."}
            )

    now = timezone.now()
    order.status = PurchaseOrderStatus.ORDERED if approve_directly else PurchaseOrderStatus.PENDING_APPROVAL
    order.submitted_at = now
    update_fields = ["status", "submitted_at", "updated_at"]
    if approve_directly:
        order.approved_by = submitted_by
        order.approved_at = now
        update_fields.extend(["approved_by", "approved_at"])
    order.save(update_fields=update_fields)
    if not approve_directly:
        recipients = User.objects.filter(is_active=True, role__in=[UserRole.MANAGER, UserRole.ADMIN])
        PurchaseOrderNotification.objects.bulk_create(
            [PurchaseOrderNotification(recipient=user, purchase_order=order) for user in recipients],
            ignore_conflicts=True,
        )

    log_audit(
        submitted_by,
        "purchase_order_approved" if approve_directly else "purchase_order_submitted_for_approval",
        "PurchaseOrder",
        order.id,
        {"order_no": order.order_no},
    )
    return order


@transaction.atomic
def approve_purchase_order(*, order, approved_by):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    if order.status != PurchaseOrderStatus.PENDING_APPROVAL:
        raise exceptions.ValidationError({"detail": "Only pending approval purchase orders can be approved."})
    order.status = PurchaseOrderStatus.ORDERED
    order.approved_by = approved_by
    order.approved_at = timezone.now()
    order.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    PurchaseOrderNotification.objects.filter(purchase_order=order).update(is_resolved=True, is_read=True, read_at=timezone.now())
    log_audit(approved_by, "purchase_order_approved", "PurchaseOrder", order.id, {"order_no": order.order_no})
    return order


@transaction.atomic
def reject_purchase_order(*, order, rejected_by, reason):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    reason = (reason or "").strip()
    if order.status != PurchaseOrderStatus.PENDING_APPROVAL:
        raise exceptions.ValidationError({"detail": "Only pending approval purchase orders can be rejected."})
    if not reason:
        raise exceptions.ValidationError({"reason": "Enter a rejection reason."})
    order.status = PurchaseOrderStatus.REJECTED
    order.rejected_by = rejected_by
    order.rejected_at = timezone.now()
    order.rejection_reason = reason
    order.save(update_fields=["status", "rejected_by", "rejected_at", "rejection_reason", "updated_at"])
    PurchaseOrderNotification.objects.filter(purchase_order=order).update(is_resolved=True, is_read=True, read_at=timezone.now())
    log_audit(rejected_by, "purchase_order_rejected", "PurchaseOrder", order.id, {"order_no": order.order_no, "reason": reason})
    return order


@transaction.atomic
def return_purchase_order_to_draft(*, order, returned_by):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    if order.status != PurchaseOrderStatus.REJECTED:
        raise exceptions.ValidationError({"detail": "Only rejected purchase orders can be returned to draft."})
    order.status = PurchaseOrderStatus.DRAFT
    order.save(update_fields=["status", "updated_at"])
    log_audit(returned_by, "purchase_order_returned_to_draft", "PurchaseOrder", order.id, {"order_no": order.order_no})
    return order


@transaction.atomic
def cancel_purchase_order(*, order, cancelled_by, reason):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    reason = (reason or "").strip()
    if not reason:
        raise exceptions.ValidationError({"reason": "Enter a cancellation reason."})
    if order.status != PurchaseOrderStatus.ORDERED:
        raise exceptions.ValidationError(
            {"detail": "Only ordered purchase orders can be cancelled."}
        )

    order.status = PurchaseOrderStatus.CANCELLED
    order.cancelled_by = cancelled_by
    order.cancelled_at = timezone.now()
    order.cancellation_reason = reason
    order.save(
        update_fields=[
            "status",
            "cancelled_by",
            "cancelled_at",
            "cancellation_reason",
            "updated_at",
        ]
    )
    log_audit(
        cancelled_by,
        "purchase_order_cancelled",
        "PurchaseOrder",
        order.id,
        {"order_no": order.order_no, "reason": reason},
    )
    return order


@transaction.atomic
def delete_purchase_order(*, order, deleted_by):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    if order.status != PurchaseOrderStatus.DRAFT:
        raise exceptions.ValidationError(
            {"detail": "Only draft purchase orders can be permanently deleted."}
        )
    order_id = order.id
    order_no = order.order_no
    order.delete()
    log_audit(
        deleted_by,
        "purchase_order_deleted",
        "PurchaseOrder",
        order_id,
        {"order_no": order_no},
    )


@transaction.atomic
def delete_purchase_order_line(*, order, line, deleted_by):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    if order.status != PurchaseOrderStatus.DRAFT:
        raise exceptions.ValidationError(
            {"detail": "Items can only be removed from draft purchase orders."}
        )
    locked_line = PurchaseOrderLine.objects.select_for_update().filter(
        id=line.id,
        order=order,
    ).first()
    if locked_line is None:
        raise exceptions.ValidationError({"detail": "Purchase order item not found."})
    product_id = locked_line.product_id
    line_id = locked_line.id
    locked_line.delete()
    log_audit(
        deleted_by,
        "purchase_order_line_deleted",
        "PurchaseOrderLine",
        line_id,
        {"order_id": str(order.id), "product_id": str(product_id)},
    )
    return order


@transaction.atomic
def receive_purchase_order(
    *,
    order,
    receipt_lines,
    received_by,
    idempotency_key,
):
    order = PurchaseOrder.objects.select_for_update().get(id=order.id)
    if PurchaseOrderReceipt.objects.filter(
        order=order,
        idempotency_key=idempotency_key,
    ).exists():
        return order
    if order.status not in {
        PurchaseOrderStatus.ORDERED,
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
    }:
        raise exceptions.ValidationError(
            {
                "detail": (
                    "Only ordered or partially received purchase orders "
                    "can receive stock."
                )
            }
        )
    if not receipt_lines:
        raise exceptions.ValidationError(
            {"detail": "Receive at least one purchase order item."}
        )

    lines_by_id = {
        str(line.id): line
        for line in PurchaseOrderLine.objects.select_for_update().select_related("product").filter(order=order)
    }

    PurchaseOrderReceipt.objects.create(
        order=order,
        idempotency_key=idempotency_key,
        received_by=received_by,
    )
    seen_line_ids = set()
    for receipt in receipt_lines:
        line = lines_by_id.get(str(receipt["line_id"]))
        if not line:
            raise exceptions.ValidationError({"detail": f"Purchase order line {receipt['line_id']} not found."})
        if line.id in seen_line_ids:
            raise exceptions.ValidationError(
                {
                    "detail": (
                        "The same order item cannot be received twice "
                        "in one submission."
                    )
                }
            )
        seen_line_ids.add(line.id)

        qty = receipt["qty_received"]
        if qty <= 0 or not _is_whole_number(qty):
            raise exceptions.ValidationError(
                {
                    "detail": (
                        "Received quantity must be a whole number "
                        "greater than zero."
                    )
                }
            )

        remaining_qty = line.qty_ordered - line.qty_received
        if qty > remaining_qty:
            raise exceptions.ValidationError({"detail": f"Received quantity exceeds remaining quantity for {line.product.sku}."})

        unit_cost = receipt.get("unit_cost") if receipt.get("unit_cost") is not None else line.unit_cost
        if unit_cost <= 0:
            raise exceptions.ValidationError(
                {"detail": "Unit Cost must be greater than zero."}
            )
        line.qty_received += qty
        # Keep the ordered unit cost unchanged. The stock transaction stores
        # this delivery's actual cost.
        line.save(update_fields=["qty_received", "updated_at"])

        apply_stock_movement(
            product=line.product,
            qty_delta=qty,
            movement_type=StockTransactionType.PURCHASE,
            performed_by=received_by,
            unit_cost=unit_cost,
            reason=f"Received {order.order_no}",
            reference_type="purchase_order",
            reference_id=order.id,
        )

    has_remaining = order.lines.filter(qty_received__lt=models.F("qty_ordered")).exists()
    order.status = PurchaseOrderStatus.PARTIALLY_RECEIVED if has_remaining else PurchaseOrderStatus.RECEIVED
    if order.status == PurchaseOrderStatus.RECEIVED:
        order.received_at = timezone.now()
        order.save(update_fields=["status", "received_at", "updated_at"])
    else:
        order.save(update_fields=["status", "updated_at"])

    log_audit(
        received_by,
        "purchase_order_received",
        "PurchaseOrder",
        order.id,
        {
            "order_no": order.order_no,
            "line_count": len(receipt_lines),
            "status": order.status,
            "idempotency_key": idempotency_key,
        },
    )
    return order


@transaction.atomic
def approve_adjustment_request(*, adjustment, reviewed_by, reason=""):
    if adjustment.status != AdjustmentStatus.PENDING:
        raise exceptions.ValidationError({"detail": "Only pending adjustments can be approved."})

    # ── CRITICAL: Segregation of Duties ──
    # No user can approve their own adjustment, regardless of role or superuser status.
    # This prevents fraud and ensures independent verification.
    if adjustment.requested_by_id == reviewed_by.id:
        raise exceptions.ValidationError(
            {"detail": "You cannot approve your own adjustment request. Another manager must review this."}
        )

    qty_delta = adjustment.delta_qty
    tx = apply_stock_movement(
        product=adjustment.product,
        qty_delta=qty_delta,
        movement_type=StockTransactionType.ADJUSTMENT,
        performed_by=adjustment.requested_by,
        approved_by=reviewed_by,
        reason=adjustment.reason,
        reference_note=adjustment.note,
        reference_type="adjustment",
        reference_id=adjustment.id,
    )

    adjustment.status = AdjustmentStatus.APPROVED
    adjustment.reviewed_by = reviewed_by
    adjustment.reviewed_at = timezone.now()
    adjustment.review_note = reason
    adjustment.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note", "updated_at"])

    log_audit(
        reviewed_by,
        "adjustment_approved",
        "AdjustmentRequest",
        adjustment.id,
        {"stock_transaction_id": str(tx.id)},
    )

    return adjustment


@transaction.atomic
def reject_adjustment_request(*, adjustment, reviewed_by, reason=""):
    if adjustment.status != AdjustmentStatus.PENDING:
        raise exceptions.ValidationError({"detail": "Only pending adjustments can be rejected."})

    adjustment.status = AdjustmentStatus.REJECTED
    adjustment.reviewed_by = reviewed_by
    adjustment.reviewed_at = timezone.now()
    adjustment.review_note = reason
    adjustment.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note", "updated_at"])

    log_audit(
        reviewed_by,
        "adjustment_rejected",
        "AdjustmentRequest",
        adjustment.id,
        {"reason": reason},
    )

    return adjustment


def get_product_or_404(product_id):
    from django.shortcuts import get_object_or_404

    return get_object_or_404(Product, id=product_id)


def _stock_take_summary(session):
    aggregates = session.lines.aggregate(
        line_count=Count("id"),
        counted_line_count=Count("counted_qty"),
        total_expected_qty=Sum("system_qty_snapshot"),
        total_counted_qty=Sum("counted_qty"),
        total_variance_qty=Sum("variance_qty"),
    )

    return {
        "line_count": aggregates["line_count"] or 0,
        "counted_line_count": aggregates["counted_line_count"] or 0,
        "total_expected_qty": aggregates["total_expected_qty"] or Decimal("0"),
        "total_counted_qty": aggregates["total_counted_qty"] or Decimal("0"),
        "total_variance_qty": aggregates["total_variance_qty"] or Decimal("0"),
    }


def _persist_stock_take_summary(session):
    summary = _stock_take_summary(session)
    for field, value in summary.items():
        setattr(session, field, value)
    session.save(update_fields=[*summary.keys(), "updated_at"])
    return summary


@transaction.atomic
def create_stock_take_session(*, title, notes, created_by):
    session = StockTakeSession.objects.create(
        title=title,
        notes=notes,
        created_by=created_by,
        status=StockTakeStatus.IN_PROGRESS,
    )
    _persist_stock_take_summary(session)
    log_audit(
        created_by,
        "stock_take_created",
        "StockTakeSession",
        session.id,
        {"title": title},
    )
    return session


@transaction.atomic
def upsert_stock_take_line(*, session, product, counted_qty, notes="", counted_by):
    session = StockTakeSession.objects.select_for_update().get(id=session.id)
    if session.status not in {StockTakeStatus.DRAFT, StockTakeStatus.IN_PROGRESS}:
        raise exceptions.ValidationError({"detail": "Only an active stock take can be edited."})

    balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
        product=product,
        defaults={"quantity_on_hand": Decimal("0")},
    )

    line, created = StockTakeLine.objects.select_for_update().get_or_create(
        session=session,
        product=product,
        defaults={
            "system_qty_snapshot": balance.quantity_on_hand,
            "counted_qty": counted_qty,
            "variance_qty": counted_qty - balance.quantity_on_hand,
            "notes": notes,
            "counted_by": counted_by,
            "counted_at": timezone.now(),
        },
    )

    if not created:
        line.counted_qty = counted_qty
        line.variance_qty = counted_qty - line.system_qty_snapshot
        line.notes = notes
        line.counted_by = counted_by
        line.counted_at = timezone.now()
        line.save(update_fields=["counted_qty", "variance_qty", "notes", "counted_by", "counted_at", "updated_at"])

    _persist_stock_take_summary(session)

    log_audit(
        counted_by,
        "stock_take_line_saved",
        "StockTakeLine",
        line.id,
        {
            "session_id": str(session.id),
            "product_id": str(product.id),
            "counted_qty": str(counted_qty),
        },
    )
    return line


@transaction.atomic
def delete_stock_take_line(*, session, line, deleted_by):
    session = StockTakeSession.objects.select_for_update().get(id=session.id)
    if session.status not in {StockTakeStatus.DRAFT, StockTakeStatus.IN_PROGRESS}:
        raise exceptions.ValidationError({"detail": "Only an active stock take can be edited."})

    product_id = str(line.product_id)
    line.delete()
    _persist_stock_take_summary(session)

    log_audit(
        deleted_by,
        "stock_take_line_deleted",
        "StockTakeLine",
        line.id,
        {
            "session_id": str(session.id),
            "product_id": product_id,
        },
    )
    return session


@transaction.atomic
def complete_stock_take_session(*, session, completed_by):
    session = StockTakeSession.objects.select_for_update().get(id=session.id)
    if session.status in {StockTakeStatus.COMPLETED, StockTakeStatus.CANCELLED}:
        raise exceptions.ValidationError({"detail": "This stock take is already closed."})
    if session.status != StockTakeStatus.PENDING_REVIEW:
        raise exceptions.ValidationError({"detail": "Submit this stock take for Manager review before completing it."})

    lines = list(session.lines.select_related("product").order_by("product__sku"))
    if not lines:
        raise exceptions.ValidationError({"detail": "Add at least one counted product before completing the stock take."})

    missing_lines = [line.product.sku for line in lines if line.counted_qty is None]
    if missing_lines:
        preview = ", ".join(missing_lines[:5])
        suffix = "..." if len(missing_lines) > 5 else ""
        raise exceptions.ValidationError(
            {"detail": f"Missing counted quantities for {preview}{suffix}."}
        )

    # Sort product IDs to prevent deadlocks with POS sales
    product_ids = sorted([line.product_id for line in lines])
    
    # Pre-fetch and lock balances
    locked_balances = {
        b.product_id: b
        for b in InventoryBalance.objects.select_for_update().filter(product_id__in=product_ids)
    }

    for line in lines:
        balance = locked_balances.get(line.product_id)
        current_stock = balance.quantity_on_hand if balance else Decimal("0")
        
        if current_stock != line.system_qty_snapshot:
            raise exceptions.ValidationError(
                {
                    "detail": (
                        f"Stock for {line.product.sku} changed during the count. "
                        "Refresh or restart the session before completing."
                    )
                }
            )

    for line in lines:
        delta = line.counted_qty - line.system_qty_snapshot
        line.variance_qty = delta
        line.counted_by = line.counted_by or completed_by
        line.counted_at = line.counted_at or timezone.now()
        line.save(update_fields=["variance_qty", "counted_by", "counted_at", "updated_at"])

        if delta != 0:
            apply_stock_movement(
                product=line.product,
                qty_delta=delta,
                movement_type=StockTransactionType.ADJUSTMENT,
                performed_by=completed_by,
                approved_by=completed_by,
                reason=f"Stock take: {session.title}",
                reference_type="stock_take",
                reference_id=session.id,
            )

    session.status = StockTakeStatus.COMPLETED
    session.completed_by = completed_by
    session.completed_at = timezone.now()
    _persist_stock_take_summary(session)
    session.save(update_fields=["status", "completed_by", "completed_at", "updated_at"])

    log_audit(
        completed_by,
        "stock_take_completed",
        "StockTakeSession",
        session.id,
        {
            "line_count": str(session.line_count),
            "counted_line_count": str(session.counted_line_count),
            "variance": str(session.total_variance_qty),
        },
    )
    return session


@transaction.atomic
def submit_stock_take_for_review(*, session, submitted_by):
    session = StockTakeSession.objects.select_for_update().get(id=session.id)
    if session.status not in {StockTakeStatus.DRAFT, StockTakeStatus.IN_PROGRESS}:
        raise exceptions.ValidationError({"detail": "Only an active stock take can be submitted for review."})
    if not session.lines.exists():
        raise exceptions.ValidationError({"detail": "Add at least one counted product before submitting."})
    session.status = StockTakeStatus.PENDING_REVIEW
    session.review_note = ""
    session.save(update_fields=["status", "review_note", "updated_at"])
    log_audit(submitted_by, "stock_take_submitted_for_review", "StockTakeSession", session.id)
    return session


@transaction.atomic
def request_stock_take_recount(*, session, reviewed_by, reason):
    session = StockTakeSession.objects.select_for_update().get(id=session.id)
    reason = (reason or "").strip()
    if session.status != StockTakeStatus.PENDING_REVIEW:
        raise exceptions.ValidationError({"detail": "Only stock takes pending review can be returned for recount."})
    if not reason:
        raise exceptions.ValidationError({"reason": "Enter a recount reason."})
    session.status = StockTakeStatus.IN_PROGRESS
    session.reviewed_by = reviewed_by
    session.reviewed_at = timezone.now()
    session.review_note = reason
    session.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note", "updated_at"])
    log_audit(reviewed_by, "stock_take_recount_requested", "StockTakeSession", session.id, {"reason": reason})
    return session
