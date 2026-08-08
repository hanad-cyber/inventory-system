import hashlib
import json
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID, uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import exceptions

from accounts.models import UserRole
from catalog.models import Product
from inventory.models import InventoryBalance, StockTransactionType
from inventory.services import apply_stock_movement, log_audit
from pos.models import (
    CashierShift,
    DiscountApproval,
    DiscountApprovalRequest,
    DiscountRequestStatus,
    IdempotencyKey,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Return,
    ReturnExchangeRequest,
    ReturnExchangeRequestStatus,
    ReturnItem,
    ReturnStatus,
    Sale,
    SaleItem,
    SaleStatus,
)


class DiscountRequestConflict(exceptions.APIException):
    status_code = 409
    default_detail = "This discount request has already been processed."
    default_code = "discount_request_processed"


class ReturnExchangeRequestConflict(exceptions.APIException):
    status_code = 409
    default_detail = "This return or exchange request has already been processed."
    default_code = "return_exchange_request_processed"


def get_current_shift(cashier):
    """Return the currently open shift for the given cashier, or None."""
    return CashierShift.objects.filter(cashier=cashier, closed_at__isnull=True).first()


def _next_receipt_no():
    stamp = timezone.now().strftime("%Y%m%d%H%M%S%f")
    return f"R-{stamp[-14:]}-{uuid4().hex[:4].upper()}"


def _reserve_idempotency_key(key, scope):
    if not key:
        return
    try:
        _, created = IdempotencyKey.objects.get_or_create(key=key, scope=scope)
    except IntegrityError as exc:
        raise exceptions.ValidationError({"detail": "Duplicate request is already being processed."}) from exc
    if not created:
        raise exceptions.ValidationError({"detail": "Duplicate request. Idempotency key already used."})


def _money(value):
    """Ensure consistent 2-decimal precision with standard accounting rounding."""
    if not value:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _require_zero_tax(value):
    tax_amount = _money(value)
    if tax_amount != Decimal("0.00"):
        raise exceptions.ValidationError(
            {"tax": "Tax is not used. New sales must have tax 0."}
        )
    return Decimal("0.00")


def _is_whole_number(value):
    return Decimal(value) == Decimal(value).to_integral_value()


def _normalize_sale_items(items_data, *, lock_products=False):
    """Load sale items using only the current catalog price."""
    if not items_data:
        raise exceptions.ValidationError({"detail": "Sale must include at least one item."})

    product_ids = sorted({item["product_id"] for item in items_data}, key=str)
    products_query = Product.objects.order_by("id")
    if lock_products:
        products_query = products_query.select_for_update()
    products_by_id = {str(product.id): product for product in products_query.filter(id__in=product_ids)}

    normalized_items = []
    requested_quantities = {}
    for item in items_data:
        product_id = item["product_id"]
        product = products_by_id.get(str(product_id))
        if product is None:
            raise exceptions.ValidationError({"detail": f"Product with ID {product_id} not found."})
        if not product.is_active:
            raise exceptions.ValidationError({"detail": f"Product {product.sku} is inactive and cannot be sold."})

        qty = Decimal(str(item["qty"]))
        if qty <= 0:
            raise exceptions.ValidationError({"detail": f"Quantity for {product.sku} must be greater than zero."})

        catalog_price = _money(product.selling_price)
        supplied_price = item.get("unit_price")
        if supplied_price is not None and _money(supplied_price) != catalog_price:
            raise exceptions.ValidationError(
                {
                    "detail": (
                        f"Item price for {product.sku} does not match the product catalog. "
                        "Use a manager-approved order discount instead of changing an item price."
                    )
                }
            )

        serial_numbers = item.get("serial_numbers", [])
        if product.requires_serial_number:
            if not _is_whole_number(qty):
                raise exceptions.ValidationError({"detail": f"{product.sku} requires whole-number quantities."})
            if len(serial_numbers) != int(qty):
                raise exceptions.ValidationError(
                    {"detail": f"{product.sku} requires exactly {int(qty)} serial numbers."}
                )
            if len(set(serial_numbers)) != len(serial_numbers):
                raise exceptions.ValidationError({"detail": f"{product.sku} has duplicate serial numbers."})

        normalized_items.append(
            {
                "product": product,
                "qty": qty,
                "unit_price": catalog_price,
                "serial_numbers": serial_numbers,
            }
        )
        requested_quantities[product.id] = requested_quantities.get(product.id, Decimal("0")) + qty

    return normalized_items, requested_quantities


def _subtotal_for_items(normalized_items):
    return _money(sum((_money(item["qty"] * item["unit_price"]) for item in normalized_items), Decimal("0")))


def _cart_fingerprint(normalized_items):
    """Return a stable, server-derived signature for product, quantity, and price."""
    aggregated = {}
    for item in normalized_items:
        product_id = str(item["product"].id)
        row = aggregated.setdefault(
            product_id,
            {"product_id": product_id, "qty": Decimal("0"), "unit_price": item["unit_price"]},
        )
        row["qty"] += item["qty"]

    payload = [
        {
            "product_id": product_id,
            "qty": str(_money(row["qty"])),
            "unit_price": str(_money(row["unit_price"])),
        }
        for product_id, row in sorted(aggregated.items())
    ]
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _discount_request_cart_fingerprint(*, normalized_items, cashier, pos_session, subtotal):
    """Bind a request to the terminal, cashier, and exact server-priced cart."""
    rows = []
    for item in normalized_items:
        rows.append(
            {
                "product_id": str(item["product"].id),
                "qty": str(_money(item["qty"])),
                "unit_price": str(_money(item["unit_price"])),
                "serial_numbers": sorted(item.get("serial_numbers", [])),
            }
        )
    payload = {
        "cashier_id": str(cashier.id),
        "pos_session_id": str(pos_session.id),
        "items": sorted(rows, key=lambda row: (row["product_id"], row["qty"], row["unit_price"], row["serial_numbers"])),
        "subtotal": str(_money(subtotal)),
    }
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_discount_amount(*, subtotal, discount):
    if discount <= 0:
        raise exceptions.ValidationError({"detail": "Discount must be greater than zero."})
    # A free giveaway is a distinct, auditable process. It must not be hidden
    # inside an ordinary sale with no payment.
    if discount >= subtotal:
        raise exceptions.ValidationError(
            {"detail": "Discount must be less than the merchandise subtotal. Free sales are not allowed."}
        )


def _validate_discount_request_amount(*, subtotal, discount):
    if discount <= Decimal("0.00"):
        raise exceptions.ValidationError({"requested_discount": "Discount must be greater than zero."})
    if discount > subtotal:
        raise exceptions.ValidationError({"requested_discount": "Discount cannot exceed the cart total."})


def _expire_discount_request(discount_request, *, now=None):
    now = now or timezone.now()
    if discount_request.status == DiscountRequestStatus.PENDING and discount_request.expires_at <= now:
        DiscountApprovalRequest.objects.filter(
            pk=discount_request.pk,
            status=DiscountRequestStatus.PENDING,
        ).update(status=DiscountRequestStatus.EXPIRED)
        discount_request.status = DiscountRequestStatus.EXPIRED
    return discount_request


@transaction.atomic
def create_discount_request(*, cashier, pos_session, items_data, requested_discount, reason):
    """Create one pending request using server-calculated prices and totals."""
    if not get_current_shift(cashier):
        raise exceptions.ValidationError({"detail": "Open a shift before requesting a discount."})

    reason = (reason or "").strip()
    if not reason:
        raise exceptions.ValidationError({"reason": "Reason is required."})

    normalized_items, _ = _normalize_sale_items(items_data, lock_products=True)
    subtotal = _subtotal_for_items(normalized_items)
    discount_amount = _money(requested_discount)
    _validate_discount_request_amount(subtotal=subtotal, discount=discount_amount)
    fingerprint = _discount_request_cart_fingerprint(
        normalized_items=normalized_items,
        cashier=cashier,
        pos_session=pos_session,
        subtotal=subtotal,
    )
    now = timezone.now()
    DiscountApprovalRequest.objects.filter(
        cashier=cashier,
        pos_session=pos_session,
        cart_fingerprint=fingerprint,
        status=DiscountRequestStatus.PENDING,
        expires_at__lte=now,
    ).update(status=DiscountRequestStatus.EXPIRED)
    existing = (
        DiscountApprovalRequest.objects.select_for_update()
        .filter(
            cashier=cashier,
            pos_session=pos_session,
            cart_fingerprint=fingerprint,
            status=DiscountRequestStatus.PENDING,
        )
        .first()
    )
    if existing is not None:
        return existing, False

    try:
        with transaction.atomic():
            discount_request = DiscountApprovalRequest.objects.create(
                cashier=cashier,
                pos_session=pos_session,
                cart_fingerprint=fingerprint,
                cart_subtotal=subtotal,
                requested_discount=discount_amount,
                final_total=_money(subtotal - discount_amount),
                reason=reason,
                expires_at=now + timedelta(seconds=getattr(settings, "DISCOUNT_REQUEST_TTL_SECONDS", 600)),
            )
    except IntegrityError:
        discount_request = DiscountApprovalRequest.objects.filter(
            cashier=cashier,
            pos_session=pos_session,
            cart_fingerprint=fingerprint,
            status=DiscountRequestStatus.PENDING,
        ).first()
        if discount_request is None:
            raise
        return discount_request, False

    log_audit(
        cashier,
        "discount_request_created",
        "DiscountApprovalRequest",
        discount_request.id,
        {
            "cart_subtotal": str(subtotal),
            "requested_discount": str(discount_amount),
            "reason": reason,
            "expires_at": discount_request.expires_at.isoformat(),
        },
    )
    return discount_request, True


@transaction.atomic
def cancel_discount_request(*, cashier, discount_request_id):
    try:
        discount_request = DiscountApprovalRequest.objects.select_for_update().get(id=discount_request_id)
    except DiscountApprovalRequest.DoesNotExist as exc:
        raise exceptions.NotFound("Discount request was not found.") from exc

    if discount_request.cashier_id != cashier.id:
        raise exceptions.PermissionDenied("You can only cancel your own discount request.")
    _expire_discount_request(discount_request)
    if discount_request.status != DiscountRequestStatus.PENDING:
        raise exceptions.ValidationError({"detail": "Only a pending discount request can be cancelled."})

    discount_request.status = DiscountRequestStatus.CANCELLED
    discount_request.save(update_fields=["status"])
    log_audit(
        cashier,
        "discount_request_cancelled",
        "DiscountApprovalRequest",
        discount_request.id,
        {"requested_discount": str(discount_request.requested_discount)},
    )
    return discount_request


@transaction.atomic
def get_discount_request(*, cashier, discount_request_id):
    try:
        discount_request = DiscountApprovalRequest.objects.select_for_update().get(id=discount_request_id)
    except DiscountApprovalRequest.DoesNotExist as exc:
        raise exceptions.NotFound("Discount request was not found.") from exc
    if discount_request.cashier_id != cashier.id:
        raise exceptions.NotFound("Discount request was not found.")
    _expire_discount_request(discount_request)
    return discount_request


def list_pending_discount_requests_for_approval():
    """Return only actionable requests after expiring stale pending rows."""
    now = timezone.now()
    DiscountApprovalRequest.objects.filter(
        status=DiscountRequestStatus.PENDING,
        expires_at__lte=now,
    ).update(status=DiscountRequestStatus.EXPIRED)
    return DiscountApprovalRequest.objects.filter(
        status=DiscountRequestStatus.PENDING,
        expires_at__gt=now,
    ).select_related("cashier").order_by("requested_at")


@transaction.atomic
def get_discount_request_for_approval(*, discount_request_id):
    try:
        discount_request = (
            DiscountApprovalRequest.objects.select_for_update().get(id=discount_request_id)
        )
    except DiscountApprovalRequest.DoesNotExist as exc:
        raise exceptions.NotFound("Discount request was not found.") from exc
    _expire_discount_request(discount_request)
    return discount_request


def review_discount_request(*, reviewer, discount_request_id, approve, rejection_reason=""):
    """Approve or reject a single pending request once, under a row lock."""
    became_expired = False
    with transaction.atomic():
        try:
            discount_request = (
            DiscountApprovalRequest.objects.select_for_update().get(id=discount_request_id)
            )
        except DiscountApprovalRequest.DoesNotExist as exc:
            raise exceptions.NotFound("Discount request was not found.") from exc

        if discount_request.status == DiscountRequestStatus.PENDING and discount_request.expires_at <= timezone.now():
            discount_request.status = DiscountRequestStatus.EXPIRED
            discount_request.save(update_fields=["status"])
            became_expired = True
        elif discount_request.status != DiscountRequestStatus.PENDING:
            raise DiscountRequestConflict(
                {"detail": f"This discount request is {discount_request.get_status_display().lower()} and cannot be reviewed."}
            )
        else:
            reviewed_at = timezone.now()
            discount_request.status = DiscountRequestStatus.APPROVED if approve else DiscountRequestStatus.REJECTED
            discount_request.reviewed_by = reviewer
            discount_request.reviewed_at = reviewed_at
            discount_request.rejection_reason = "" if approve else (rejection_reason or "").strip()
            discount_request.save(
                update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason"]
            )
            log_audit(
                reviewer,
                "discount_request_approved" if approve else "discount_request_rejected",
                "DiscountApprovalRequest",
                discount_request.id,
                {
                    "cashier_id": str(discount_request.cashier_id),
                    "requested_discount": str(discount_request.requested_discount),
                    "rejection_reason": discount_request.rejection_reason,
                },
            )
    if became_expired:
        raise exceptions.ValidationError({"detail": "This discount request has expired and cannot be reviewed."})
    return discount_request


def apply_discount_request(*, cashier, pos_session, discount_request_id, items_data):
    """Apply an approved request to the matching checkout cart once."""
    cart_changed = False
    with transaction.atomic():
        try:
            discount_request = DiscountApprovalRequest.objects.select_for_update().get(id=discount_request_id)
        except DiscountApprovalRequest.DoesNotExist as exc:
            raise exceptions.NotFound("Discount request was not found.") from exc

        if discount_request.cashier_id != cashier.id:
            raise exceptions.PermissionDenied("This discount request belongs to a different cashier.")
        if discount_request.pos_session_id != pos_session.id:
            raise exceptions.ValidationError({"detail": "Cart changed. Send a new discount request."})
        _expire_discount_request(discount_request)
        if discount_request.status != DiscountRequestStatus.APPROVED:
            raise exceptions.ValidationError({"detail": f"This discount request is {discount_request.get_status_display().lower()} and cannot be applied."})

        normalized_items, _ = _normalize_sale_items(items_data, lock_products=True)
        subtotal = _subtotal_for_items(normalized_items)
        fingerprint = _discount_request_cart_fingerprint(
            normalized_items=normalized_items,
            cashier=cashier,
            pos_session=pos_session,
            subtotal=subtotal,
        )
        if fingerprint != discount_request.cart_fingerprint:
            discount_request.status = DiscountRequestStatus.CANCELLED
            discount_request.rejection_reason = "Cart changed. Send a new discount request."
            discount_request.save(update_fields=["status", "rejection_reason"])
            cart_changed = True
        else:
            discount_request.status = DiscountRequestStatus.APPLIED
            discount_request.applied_at = timezone.now()
            discount_request.save(update_fields=["status", "applied_at"])
            log_audit(
                cashier,
                "discount_request_applied",
                "DiscountApprovalRequest",
                discount_request.id,
                {
                    "cart_subtotal": str(subtotal),
                    "approved_discount": str(discount_request.requested_discount),
                    "final_total": str(discount_request.final_total),
                },
            )
    if cart_changed:
        raise exceptions.ValidationError({"detail": "Cart changed. Send a new discount request."})
    return discount_request


def _get_applied_discount_request(*, request_id, cashier, pos_session, normalized_items, subtotal):
    try:
        # reviewed_by is nullable. PostgreSQL rejects FOR UPDATE when it is
        # combined with that nullable outer join, so lock only this concrete
        # request row and let Django load the manager separately if needed.
        discount_request = DiscountApprovalRequest.objects.select_for_update().get(id=request_id)
    except DiscountApprovalRequest.DoesNotExist as exc:
        raise exceptions.ValidationError({"detail": "Discount request was not found."}) from exc

    if discount_request.cashier_id != cashier.id:
        raise exceptions.ValidationError({"detail": "This discount request belongs to a different cashier."})
    if discount_request.pos_session_id != pos_session.id:
        raise exceptions.ValidationError({"detail": "Cart changed. Send a new discount request."})
    if discount_request.sale_id is not None:
        raise exceptions.ValidationError({"detail": "This discount request has already been used."})
    if discount_request.expires_at <= timezone.now():
        if discount_request.status in {DiscountRequestStatus.PENDING, DiscountRequestStatus.APPROVED, DiscountRequestStatus.APPLIED}:
            discount_request.status = DiscountRequestStatus.EXPIRED
            discount_request.save(update_fields=["status"])
        raise exceptions.ValidationError({"detail": "Approval expired. Send a new discount request."})
    if discount_request.status != DiscountRequestStatus.APPLIED:
        raise exceptions.ValidationError({"detail": "Apply the approved discount before completing this sale."})
    fingerprint = _discount_request_cart_fingerprint(
        normalized_items=normalized_items,
        cashier=cashier,
        pos_session=pos_session,
        subtotal=subtotal,
    )
    if fingerprint != discount_request.cart_fingerprint:
        discount_request.status = DiscountRequestStatus.CANCELLED
        discount_request.rejection_reason = "Cart changed. Send a new discount request."
        discount_request.save(update_fields=["status", "rejection_reason"])
        raise exceptions.ValidationError({"detail": "Cart changed. Send a new discount request."})
    return discount_request


def _ensure_verified_payment_methods(payments_data):
    """Reject non-cash payments until the server can verify them with a provider."""
    for payment_data in payments_data:
        if payment_data.get("method") != PaymentMethod.CASH:
            raise exceptions.ValidationError(
                {
                    "payments": (
                        "Only cash payments are supported until a verified card or mobile-money "
                        "payment integration is enabled."
                    )
                }
            )


@transaction.atomic
def create_discount_approval(*, cashier, approved_by, items_data, tax=Decimal("0"), discount=Decimal("0"), reason=""):
    """Create a short-lived, single-use manager approval for one exact cart."""
    if cashier.id == approved_by.id:
        raise exceptions.ValidationError({"detail": "A cashier cannot approve their own discount."})
    if not approved_by.is_active or approved_by.role != UserRole.MANAGER:
        raise exceptions.ValidationError({"detail": "Only an active manager can approve a discount."})
    if not get_current_shift(cashier):
        raise exceptions.ValidationError({"detail": "Open a shift before requesting a manager discount."})

    reason = (reason or "").strip()
    if not reason:
        raise exceptions.ValidationError({"detail": "A discount reason is required."})

    tax_amount = _require_zero_tax(tax)

    normalized_items, _ = _normalize_sale_items(items_data, lock_products=True)
    subtotal = _subtotal_for_items(normalized_items)
    discount_amount = _money(discount)
    _validate_discount_amount(subtotal=subtotal, discount=discount_amount)

    approval = DiscountApproval.objects.create(
        cashier=cashier,
        approved_by=approved_by,
        cart_fingerprint=_cart_fingerprint(normalized_items),
        approved_subtotal=subtotal,
        tax_amount=tax_amount,
        discount_amount=discount_amount,
        reason=reason,
        expires_at=timezone.now() + timedelta(seconds=getattr(settings, "DISCOUNT_APPROVAL_TTL_SECONDS", 120)),
    )
    log_audit(
        approved_by,
        "discount_approved",
        "DiscountApproval",
        approval.id,
        {
            "cashier_id": str(cashier.id),
            "subtotal": str(subtotal),
            "tax": str(tax_amount),
            "discount": str(discount_amount),
            "reason": reason,
            "expires_at": approval.expires_at.isoformat(),
        },
    )
    return approval


def _get_valid_discount_approval(*, approval_id, cashier, normalized_items, subtotal, tax_amount):
    try:
        approval = DiscountApproval.objects.select_for_update().select_related("approved_by").get(id=approval_id)
    except DiscountApproval.DoesNotExist as exc:
        raise exceptions.ValidationError({"detail": "Discount approval was not found."}) from exc

    if approval.cashier_id != cashier.id:
        raise exceptions.ValidationError({"detail": "This discount approval belongs to a different cashier."})
    if approval.consumed_at is not None or approval.sale_id is not None:
        raise exceptions.ValidationError({"detail": "This discount approval has already been used."})
    if approval.expires_at <= timezone.now():
        raise exceptions.ValidationError({"detail": "This discount approval has expired. Ask the manager to approve it again."})
    if approval.cart_fingerprint != _cart_fingerprint(normalized_items):
        raise exceptions.ValidationError({"detail": "The cart changed after approval. Ask the manager to approve the updated cart."})
    if approval.approved_subtotal != subtotal or approval.tax_amount != tax_amount:
        raise exceptions.ValidationError({"detail": "The approved order total no longer matches this sale."})
    _validate_discount_amount(subtotal=subtotal, discount=approval.discount_amount)
    return approval


@transaction.atomic
def create_sale(
    *,
    cashier,
    items_data,
    payments_data,
    tax=Decimal("0"),
    discount=Decimal("0"),
    discount_approval_id=None,
    discount_request_id=None,
    pos_session=None,
    idempotency_key=None,
    customer_phone="",
    stock_movement_reference_type="sale",
    stock_movement_reason="",
):
    if idempotency_key:
        existing_sale = Sale.objects.filter(idempotency_key=idempotency_key).first()
        if existing_sale:
            return existing_sale
        _reserve_idempotency_key(idempotency_key, "sale")

    # ── CRITICAL: Require an open shift before processing any sale ──
    active_shift = get_current_shift(cashier)
    if not active_shift:
        raise exceptions.ValidationError(
            {"detail": "You must open a shift before processing sales. Please open a shift first."}
        )

    tax_amount = _require_zero_tax(tax)

    if _money(discount) != Decimal("0.00"):
        raise exceptions.ValidationError(
            {"detail": "Direct discounts are not allowed. Request a manager-approved discount for this cart."}
        )

    normalized_items, requested_quantities = _normalize_sale_items(items_data, lock_products=True)
    subtotal = _subtotal_for_items(normalized_items)
    approval = None
    discount_request = None
    discount_amount = Decimal("0.00")
    if discount_approval_id and discount_request_id:
        raise exceptions.ValidationError({"detail": "Use one discount authorization for a sale."})
    if discount_approval_id:
        approval = _get_valid_discount_approval(
            approval_id=discount_approval_id,
            cashier=cashier,
            normalized_items=normalized_items,
            subtotal=subtotal,
            tax_amount=tax_amount,
        )
        discount_amount = approval.discount_amount
    elif discount_request_id:
        if pos_session is None:
            raise exceptions.ValidationError({"detail": "POS terminal session is required for this discount request."})
        discount_request = _get_applied_discount_request(
            request_id=discount_request_id,
            cashier=cashier,
            pos_session=pos_session,
            normalized_items=normalized_items,
            subtotal=subtotal,
        )
        discount_amount = discount_request.requested_discount

    total = _money(subtotal - discount_amount)
    high_value_categories = {"phones", "phone", "laptops", "laptop", "tablets", "tablet"}
    has_high_value_item = any((item["product"].category or "").strip().lower() in high_value_categories for item in normalized_items)
    customer_phone = (customer_phone or "").strip()
    if (total >= Decimal("100.00") or has_high_value_item) and not customer_phone:
        raise exceptions.ValidationError({"customer_phone": "Customer phone is required for this sale."})
    if total < Decimal("0.00"):
        raise exceptions.ValidationError({"detail": "Sale total cannot be negative."})
    if total == 0 and not discount_request:
        raise exceptions.ValidationError({"detail": "A normal sale must have a positive total."})
    if total > 0 and not payments_data:
        raise exceptions.ValidationError({"detail": "Sale requires at least one payment."})
    _ensure_verified_payment_methods(payments_data)

    # ── CRITICAL: Deadlock & Race Condition Prevention ──
    # Sort product IDs to always lock rows in the same order, preventing deadlocks.
    # Use a single query to lock all relevant balances at once.
    product_ids = sorted(requested_quantities.keys())
    locked_balances = {
        b.product_id: b
        for b in InventoryBalance.objects.select_for_update().filter(product_id__in=product_ids)
    }

    for product_id in product_ids:
        requested_qty = requested_quantities[product_id]
        balance = locked_balances.get(product_id)

        # If no balance exists, it means stock is exactly 0.
        current_stock = balance.quantity_on_hand if balance else Decimal("0")

        if current_stock < requested_qty:
            product_sku = next(item["product"].sku for item in normalized_items if item["product"].id == product_id)
            raise exceptions.ValidationError(
                {
                    "detail": (
                        f"Insufficient stock for {product_sku}. "
                        f"Available: {current_stock}, requested: {requested_qty}."
                    )
                }
            )

    try:
        sale = Sale.objects.create(
            receipt_no=_next_receipt_no(),
            cashier=cashier,
            status=SaleStatus.PENDING_PAYMENT,
            subtotal=subtotal,
            tax=tax_amount,
            discount=discount_amount,
            discount_reason=(approval.reason if approval else (discount_request.reason if discount_request else "")),
            discount_approved_by=(approval.approved_by if approval else (discount_request.reviewed_by if discount_request else None)),
            total=total,
            idempotency_key=idempotency_key,
            forced_offline_sync=False,
            customer_phone=customer_phone,
        )
    except IntegrityError as exc:
        existing_sale = Sale.objects.filter(idempotency_key=idempotency_key).first()
        if existing_sale:
            return existing_sale
        raise exceptions.ValidationError({"detail": "Could not process duplicate sale request safely."}) from exc

    prepared_items = []

    for item in normalized_items:
        line_total = _money(item["qty"] * item["unit_price"])

        sale_item = SaleItem.objects.create(
            sale=sale,
            product=item["product"],
            qty=item["qty"],
            unit_price=item["unit_price"],
            line_total=line_total,
            serial_numbers=item["serial_numbers"],
        )
        prepared_items.append(sale_item)

    confirmed_payment_total = Decimal("0")
    for payment_data in payments_data:
        status_value = payment_data.get("status", PaymentStatus.CONFIRMED)
        if status_value in {PaymentStatus.CONFIRMED, PaymentStatus.RECORDED}:
            confirmed_payment_total += _money(payment_data["amount"])

    if _money(confirmed_payment_total) != total:
        raise exceptions.ValidationError(
            {"detail": "Payment amount must exactly match the sale total. Partial payments (layaways) are not currently supported."}
        )

    paid_total = Decimal("0")
    for payment_data in payments_data:
        status_value = payment_data.get("status", PaymentStatus.CONFIRMED)
        payment = Payment.objects.create(
            sale=sale,
            method=payment_data["method"],
            amount=_money(payment_data["amount"]),
            status=status_value,
            provider_ref=payment_data.get("provider_ref", ""),
            metadata=payment_data.get("metadata", {}),
        )
        if payment.status in {PaymentStatus.CONFIRMED, PaymentStatus.RECORDED}:
            paid_total += payment.amount

    paid_total = _money(paid_total)
    sale.paid_total = paid_total

    sale.status = SaleStatus.PAID
    for sale_item in prepared_items:
        apply_stock_movement(
            product=sale_item.product,
            qty_delta=-sale_item.qty,
            movement_type=StockTransactionType.SALE,
            performed_by=cashier,
            reason=stock_movement_reason or f"Sale {sale.receipt_no}",
            reference_type=stock_movement_reference_type,
            reference_id=sale.id,
        )

    if approval:
        approval.sale = sale
        approval.consumed_at = timezone.now()
        approval.save(update_fields=["sale", "consumed_at"])
        log_audit(
            cashier,
            "discount_used",
            "DiscountApproval",
            approval.id,
            {"sale_id": str(sale.id), "receipt_no": sale.receipt_no, "discount": str(discount_amount)},
        )
    if discount_request:
        discount_request.sale = sale
        discount_request.save(update_fields=["sale"])
        log_audit(
            cashier,
            "discount_request_sale_completed",
            "DiscountApprovalRequest",
            discount_request.id,
            {"sale_id": str(sale.id), "receipt_no": sale.receipt_no, "discount": str(discount_amount)},
        )

    sale.save(update_fields=["paid_total", "status", "updated_at"])

    log_audit(
        cashier,
        "sale_created",
        "Sale",
        sale.id,
        {
            "receipt_no": sale.receipt_no,
            "status": sale.status,
            "discount": str(discount_amount),
            "discount_approval_id": str(approval.id) if approval else None,
            "discount_request_id": str(discount_request.id) if discount_request else None,
        },
    )

    return sale


@transaction.atomic
def create_return(
    *,
    cashier,
    sale,
    reason,
    items_data,
    idempotency_key=None,
    condition="sellable",
    restock=True,
    receipt_confirmed=True,
    approved_by=None,
    approval_reason="",
    exception_reason="",
    exchange_sale=None,
    customer_difference=Decimal("0"),
):
    if idempotency_key:
        existing_return = Return.objects.filter(idempotency_key=idempotency_key).first()
        if existing_return:
            return existing_return
        _reserve_idempotency_key(idempotency_key, "return")

    # Lock every return against the sale so concurrent cashiers cannot consume
    # the same returnable quantity.
    sale = Sale.objects.select_for_update().get(pk=sale.pk)

    # ── CRITICAL: Shift Enforcement for Refunds ──
    active_shift = get_current_shift(cashier)
    if not active_shift:
        raise exceptions.ValidationError(
            {"detail": "You must open a shift before processing returns so the cash drawer can be reconciled."}
        )

    if sale.status != SaleStatus.PAID:
        raise exceptions.ValidationError({"detail": "Returns are allowed only for paid sales."})

    if not items_data:
        raise exceptions.ValidationError({"detail": "Return must include at least one item."})

    sale_item_ids = [item["sale_item_id"] for item in items_data]
    if len(sale_item_ids) != len(set(sale_item_ids)):
        raise exceptions.ValidationError({"detail": "Each sale item can be returned only once per request."})

    try:
        return_record = Return.objects.create(
            sale=sale,
            cashier=cashier,
            reason=reason,
            refund_total=Decimal("0"),
            idempotency_key=idempotency_key,
            status=ReturnStatus.COMPLETED,
            condition=condition,
            restocked=restock,
            receipt_confirmed=receipt_confirmed,
            approved_by=approved_by,
            approved_at=timezone.now() if approved_by else None,
            approval_reason=approval_reason,
            exception_reason=exception_reason,
            exchange_sale=exchange_sale,
            customer_difference=customer_difference,
            completed_at=timezone.now(),
        )
    except IntegrityError as exc:
        existing_return = Return.objects.filter(idempotency_key=idempotency_key).first()
        if existing_return:
            return existing_return
        raise exceptions.ValidationError({"detail": "Could not process duplicate return request safely."}) from exc

    refund_total = Decimal("0")
    already_refunded_total = (
        Return.objects.filter(sale=sale).aggregate(total=Sum("refund_total")).get("total") or Decimal("0")
    )
    remaining_refundable_total = max(sale.total - already_refunded_total, Decimal("0"))

    # ── CRITICAL: Prevent Return Deadlocks ──
    # Sort items by product ID so apply_stock_movement acquires locks in consistent order
    sale_item_map = {
        item.id: item
        for item in SaleItem.objects.select_for_update().select_related("product").filter(id__in=sale_item_ids, sale=sale)
    }
    if len(sale_item_map) != len(sale_item_ids):
        raise exceptions.ValidationError({"detail": "One or more items were not sold on this receipt."})

    items_data = sorted(items_data, key=lambda x: sale_item_map[x["sale_item_id"]].product_id)

    for item in items_data:
        sale_item = sale_item_map[item["sale_item_id"]]
        qty = Decimal(str(item["qty"]))
        if qty <= 0:
            raise exceptions.ValidationError({"detail": "Return quantity must be greater than zero."})

        already_returned = (
            ReturnItem.objects.filter(sale_item=sale_item)
            .aggregate(total=Sum("qty"))
            .get("total")
            or Decimal("0")
        )
        remaining_qty = sale_item.qty - already_returned
        if qty > remaining_qty:
            raise exceptions.ValidationError({"detail": "Return quantity exceeds sold quantity."})

        # ── CRITICAL: Physical Fraud Loop Prevention (Serial Numbers) ──
        serial_numbers = item.get("serial_numbers", [])
        if sale_item.product.requires_serial_number:
            if not _is_whole_number(qty):
                raise exceptions.ValidationError({"detail": f"{sale_item.product.sku} requires whole-number quantities."})
            if len(serial_numbers) != int(qty):
                raise exceptions.ValidationError(
                    {"detail": f"Must provide exactly {int(qty)} serial numbers for {sale_item.product.sku}."}
                )
            if len(set(serial_numbers)) != len(serial_numbers):
                raise exceptions.ValidationError({"detail": f"{sale_item.product.sku} has duplicate serial numbers."})
            
            sold_serials = set(sale_item.serial_numbers)
            returned_serials = set(serial_numbers)
            if not returned_serials.issubset(sold_serials):
                raise exceptions.ValidationError(
                    {"detail": f"One or more serial numbers were not sold on this receipt for {sale_item.product.sku}."}
                )
                
            already_returned_serials = set()
            for ri in ReturnItem.objects.filter(sale_item=sale_item):
                already_returned_serials.update(ri.serial_numbers)
                
            if returned_serials.intersection(already_returned_serials):
                raise exceptions.ValidationError(
                    {"detail": f"One or more serial numbers for {sale_item.product.sku} have already been returned."}
                )

        gross_line_refund = qty * sale_item.unit_price
        if sale.subtotal > 0:
            line_refund = _money(gross_line_refund * (sale.total / sale.subtotal))
        else:
            line_refund = Decimal("0")
        line_refund = min(line_refund, remaining_refundable_total)
        remaining_refundable_total -= line_refund

        ReturnItem.objects.create(
            return_record=return_record,
            sale_item=sale_item,
            qty=qty,
            line_refund=line_refund,
            serial_numbers=serial_numbers,
        )
        refund_total += line_refund

        if restock:
            apply_stock_movement(
                product=sale_item.product,
                qty_delta=qty,
                movement_type=StockTransactionType.RETURN,
                performed_by=cashier,
                approved_by=approved_by,
                reason=f"Customer return ({condition}) for {sale.receipt_no}",
                reference_type="return",
                reference_id=return_record.id,
            )

    return_record.refund_total = refund_total
    return_record.save(update_fields=["refund_total"])

    if already_refunded_total + refund_total >= sale.total:
        sale.status = SaleStatus.REFUNDED
        sale.save(update_fields=["status", "updated_at"])

    log_audit(
        cashier,
        "return_created",
        "Return",
        return_record.id,
        {"sale_id": str(sale.id), "refund_total": str(refund_total)},
    )
    return return_record


@transaction.atomic
def create_exchange(
    *,
    cashier,
    sale,
    reason,
    items_data,
    replacement_items,
    condition,
    receipt_confirmed,
    approved_by=None,
    approval_reason="",
    idempotency_key=None,
):
    """Complete an approved return and optional replacement as one transaction."""
    if idempotency_key:
        existing_return = Return.objects.select_related("sale", "exchange_sale").filter(idempotency_key=idempotency_key).first()
        if existing_return:
            deadline = timezone.localtime(existing_return.sale.created_at).date() + timedelta(days=7)
            return existing_return, existing_return.exchange_sale, deadline
    if condition not in {"sellable", "opened_sellable", "damaged", "not_sellable"}:
        raise exceptions.ValidationError({"condition": "Choose a valid return condition."})
    if not items_data:
        raise exceptions.ValidationError({"items": "Select at least one item to return."})

    # The original sale and its lines stay locked through the entire exchange.
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    sale_item_ids = [item["sale_item_id"] for item in items_data]
    if len(sale_item_ids) != len(set(sale_item_ids)):
        raise exceptions.ValidationError({"items": "Each original sale item can be returned only once per exchange."})
    original_items = {
        item.id: item
        for item in SaleItem.objects.select_for_update().filter(sale=sale, id__in=sale_item_ids)
    }
    if len(original_items) != len(sale_item_ids):
        raise exceptions.ValidationError({"items": "One or more selected items were not sold on this receipt."})

    deadline = timezone.localtime(sale.created_at).date() + timedelta(days=7)
    expired = timezone.localdate() > deadline
    normalized_replacements = _normalize_sale_items(replacement_items, lock_products=True)[0] if replacement_items else []
    replacement_total = _subtotal_for_items(normalized_replacements)
    requires_approval = expired or not receipt_confirmed or condition in {"damaged", "not_sellable"}
    if requires_approval and approved_by is None:
        raise exceptions.ValidationError({"detail": "Manager approval is required for this return or exchange."})
    if (expired or not receipt_confirmed) and not approval_reason.strip():
        raise exceptions.ValidationError({"approval_reason": "A manager approval or exception reason is required."})

    exception_parts = []
    if expired:
        exception_parts.append("Return period expired")
    if not receipt_confirmed:
        exception_parts.append("Original receipt not presented; sale found by phone")
    if condition != "sellable":
        exception_parts.append(f"Condition: {condition.replace('_', ' ')}")
    exception_reason = "; ".join(exception_parts)
    # An opened but working item can return to normal stock. Only faulty or
    # damaged items stay out of sellable inventory, after manager review.
    restock = condition in {"sellable", "opened_sellable"}
    return_record = create_return(
        cashier=cashier,
        sale=sale,
        reason=reason,
        items_data=items_data,
        idempotency_key=idempotency_key,
        condition=condition,
        restock=restock,
        receipt_confirmed=receipt_confirmed,
        approved_by=approved_by,
        approval_reason=approval_reason,
        exception_reason=exception_reason,
    )

    replacement_sale = None
    if replacement_items:
        # Full sale value less the return refund is the recorded net cash change.
        replacement_sale = create_sale(
            cashier=cashier,
            items_data=replacement_items,
            payments_data=[{"method": PaymentMethod.CASH, "amount": replacement_total}],
            idempotency_key=f"exchange-sale:{idempotency_key}" if idempotency_key else None,
            customer_phone=sale.customer_phone,
            stock_movement_reference_type="exchange_sale",
            stock_movement_reason=f"Exchange sale for {sale.receipt_no}",
        )
    difference = _money(replacement_total - return_record.refund_total)
    return_record.exchange_sale = replacement_sale
    return_record.customer_difference = difference
    return_record.save(update_fields=["exchange_sale", "customer_difference"])
    log_audit(cashier, "exchange_completed", "Return", return_record.id, {
        "sale_id": str(sale.id),
        "replacement_sale_id": str(replacement_sale.id) if replacement_sale else None,
        "refund_total": str(return_record.refund_total),
        "customer_difference": str(difference),
        "condition": condition,
        "restocked": restock,
        "approved_by": str(approved_by.id) if approved_by else None,
    })
    return return_record, replacement_sale, deadline


def _return_exchange_requires_approval(*, sale, condition, receipt_confirmed):
    deadline = timezone.localtime(sale.created_at).date() + timedelta(days=7)
    return timezone.localdate() > deadline or not receipt_confirmed or condition in {"damaged", "not_sellable"}


def _return_exchange_request_snapshot(*, sale, items_data, replacement_items):
    """Validate current data and make a display-safe, server-priced request snapshot."""
    if sale.status != SaleStatus.PAID:
        raise exceptions.ValidationError({"detail": "Returns are allowed only for paid sales."})
    if not items_data:
        raise exceptions.ValidationError({"items": "Select at least one item to return."})

    sale_item_ids = [item["sale_item_id"] for item in items_data]
    if len(sale_item_ids) != len(set(sale_item_ids)):
        raise exceptions.ValidationError({"items": "Each sale item can be returned only once per request."})
    sale_items = {
        item.id: item
        for item in SaleItem.objects.select_related("product").filter(sale=sale, id__in=sale_item_ids)
    }
    if len(sale_items) != len(sale_item_ids):
        raise exceptions.ValidationError({"items": "One or more items were not sold on this receipt."})

    returned_items = []
    return_credit = Decimal("0.00")
    for item in items_data:
        sale_item = sale_items[item["sale_item_id"]]
        qty = Decimal(str(item["qty"]))
        already_returned = ReturnItem.objects.filter(sale_item=sale_item).aggregate(total=Sum("qty")).get("total") or Decimal("0")
        if qty <= 0 or qty > sale_item.qty - already_returned:
            raise exceptions.ValidationError({"detail": "Return quantity exceeds sold quantity."})
        line_credit = _money(qty * sale_item.unit_price * (sale.total / sale.subtotal)) if sale.subtotal else Decimal("0.00")
        return_credit += line_credit
        returned_items.append({
            "sale_item_id": str(sale_item.id), "qty": str(qty), "serial_numbers": item.get("serial_numbers", []),
            "product_name": sale_item.product.name, "product_sku": sale_item.product.sku,
            "unit_price": str(sale_item.unit_price), "line_credit": str(line_credit),
        })

    normalized_replacements, requested_quantities = _normalize_sale_items(replacement_items, lock_products=False) if replacement_items else ([], {})
    balances = {balance.product_id: balance.quantity_on_hand for balance in InventoryBalance.objects.filter(product_id__in=requested_quantities)}
    for product_id, qty in requested_quantities.items():
        if balances.get(product_id, Decimal("0")) < qty:
            raise exceptions.ValidationError({"detail": "Insufficient replacement stock."})
    replacement_snapshot = [
        {
            "product_id": str(item["product"].id), "qty": str(item["qty"]), "serial_numbers": item["serial_numbers"],
            "product_name": item["product"].name, "product_sku": item["product"].sku,
            "unit_price": str(item["unit_price"]),
        }
        for item in normalized_replacements
    ]
    replacement_total = _subtotal_for_items(normalized_replacements) if normalized_replacements else Decimal("0.00")
    return returned_items, replacement_snapshot, _money(return_credit), replacement_total


@transaction.atomic
def create_return_exchange_request(*, cashier, sale, reason, items_data, replacement_items, condition, receipt_confirmed):
    if condition not in {"sellable", "opened_sellable", "damaged", "not_sellable"}:
        raise exceptions.ValidationError({"condition": "Choose a valid return condition."})
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if not _return_exchange_requires_approval(sale=sale, condition=condition, receipt_confirmed=receipt_confirmed):
        raise exceptions.ValidationError({"detail": "This return does not require manager approval."})
    returned_items, replacement_snapshot, return_credit, replacement_total = _return_exchange_request_snapshot(
        sale=sale, items_data=items_data, replacement_items=replacement_items,
    )
    request = ReturnExchangeRequest.objects.create(
        sale=sale, cashier=cashier, reason=reason, condition=condition, receipt_confirmed=receipt_confirmed,
        returned_items=returned_items, replacement_items=replacement_snapshot, return_credit=return_credit,
        replacement_total=replacement_total, customer_difference=_money(replacement_total - return_credit),
    )
    log_audit(cashier, "return_exchange_approval_requested", "ReturnExchangeRequest", request.id, {
        "sale_id": str(sale.id), "condition": condition, "return_credit": str(return_credit),
        "replacement_total": str(replacement_total),
    })
    return request


def get_return_exchange_request(*, cashier, request_id):
    try:
        request = ReturnExchangeRequest.objects.select_related("sale", "reviewed_by").get(id=request_id)
    except ReturnExchangeRequest.DoesNotExist as exc:
        raise exceptions.NotFound("Return or exchange request was not found.") from exc
    if request.cashier_id != cashier.id:
        raise exceptions.NotFound("Return or exchange request was not found.")
    return request


def list_pending_return_exchange_requests():
    return ReturnExchangeRequest.objects.filter(status=ReturnExchangeRequestStatus.PENDING).select_related("sale", "cashier").order_by("requested_at")


@transaction.atomic
def review_return_exchange_request(*, reviewer, request_id, approve, rejection_reason=""):
    try:
        request = ReturnExchangeRequest.objects.select_for_update().get(id=request_id)
    except ReturnExchangeRequest.DoesNotExist as exc:
        raise exceptions.NotFound("Return or exchange request was not found.") from exc
    if request.status != ReturnExchangeRequestStatus.PENDING:
        raise ReturnExchangeRequestConflict({"detail": "This return or exchange request has already been reviewed."})
    request.status = ReturnExchangeRequestStatus.APPROVED if approve else ReturnExchangeRequestStatus.REJECTED
    request.reviewed_by = reviewer
    request.reviewed_at = timezone.now()
    request.rejection_reason = "" if approve else rejection_reason.strip()
    request.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason"])
    log_audit(reviewer, "return_exchange_request_approved" if approve else "return_exchange_request_rejected", "ReturnExchangeRequest", request.id, {
        "sale_id": str(request.sale_id), "cashier_id": str(request.cashier_id), "rejection_reason": request.rejection_reason,
    })
    return request


@transaction.atomic
def complete_return_exchange_request(*, cashier, request_id, idempotency_key=None):
    try:
        request = ReturnExchangeRequest.objects.select_for_update().select_related("sale", "reviewed_by").get(id=request_id)
    except ReturnExchangeRequest.DoesNotExist as exc:
        raise exceptions.NotFound("Return or exchange request was not found.") from exc
    if request.cashier_id != cashier.id:
        raise exceptions.PermissionDenied("This return or exchange request belongs to a different cashier.")
    if request.status == ReturnExchangeRequestStatus.COMPLETED and request.completed_return_id:
        deadline = timezone.localtime(request.sale.created_at).date() + timedelta(days=7)
        return request.completed_return, request.completed_return.exchange_sale, deadline
    if request.status != ReturnExchangeRequestStatus.APPROVED:
        raise exceptions.ValidationError({"detail": "Manager approval is required before completing this return or exchange."})
    items_data = [
        {
            **{key: item[key] for key in ("qty", "serial_numbers") if key in item},
            "sale_item_id": UUID(str(item["sale_item_id"])),
        }
        for item in request.returned_items
    ]
    replacement_items = [{key: item[key] for key in ("product_id", "qty", "serial_numbers") if key in item} for item in request.replacement_items]
    return_record, replacement_sale, deadline = create_exchange(
        cashier=cashier, sale=request.sale, reason=request.reason, items_data=items_data,
        replacement_items=replacement_items, condition=request.condition, receipt_confirmed=request.receipt_confirmed,
        approved_by=request.reviewed_by, approval_reason="Manager-approved return or exchange request.", idempotency_key=idempotency_key,
    )
    request.status = ReturnExchangeRequestStatus.COMPLETED
    request.completed_return = return_record
    request.save(update_fields=["status", "completed_return"])
    log_audit(cashier, "return_exchange_request_completed", "ReturnExchangeRequest", request.id, {"return_id": str(return_record.id)})
    return return_record, replacement_sale, deadline


@transaction.atomic
def open_shift(*, cashier, opening_float=Decimal("0")):
    existing_open = CashierShift.objects.filter(cashier=cashier, closed_at__isnull=True).first()
    if existing_open:
        raise exceptions.ValidationError({"detail": "Cashier already has an open shift."})

    shift = CashierShift.objects.create(cashier=cashier, opening_float=opening_float)
    log_audit(cashier, "shift_opened", "CashierShift", shift.id, {"opening_float": str(opening_float)})
    return shift


@transaction.atomic
def close_shift(*, cashier, counted_total):
    shift = CashierShift.objects.filter(cashier=cashier, closed_at__isnull=True).first()
    if not shift:
        raise exceptions.ValidationError({"detail": "No open shift found."})

    closed_at = timezone.now()

    # Sum all CASH payments received during this shift window.
    cash_payments_total = (
        Payment.objects.filter(
            sale__cashier=cashier,
            method=PaymentMethod.CASH,
            status__in={PaymentStatus.CONFIRMED, PaymentStatus.RECORDED},
            created_at__gte=shift.opened_at,
            created_at__lte=closed_at,
        )
        .aggregate(total=Sum("amount"))
        .get("total")
        or Decimal("0")
    )

    # Sum all refunds processed during this shift window.
    # Assumption: Returns are paid out in cash from the drawer.
    refunds_total = (
        Return.objects.filter(
            cashier=cashier,
            created_at__gte=shift.opened_at,
            created_at__lte=closed_at,
        )
        .aggregate(total=Sum("refund_total"))
        .get("total")
        or Decimal("0")
    )

    expected_total = shift.opening_float + cash_payments_total - refunds_total
    variance = counted_total - expected_total

    shift.closed_at = closed_at
    shift.expected_total = expected_total
    shift.counted_total = counted_total
    shift.variance = variance
    shift.save(update_fields=["closed_at", "expected_total", "counted_total", "variance"])

    log_audit(
        cashier,
        "shift_closed",
        "CashierShift",
        shift.id,
        {
            "opening_float": str(shift.opening_float),
            "cash_payments": str(cash_payments_total),
            "refunds": str(refunds_total),
            "expected_total": str(expected_total),
            "counted_total": str(counted_total),
            "variance": str(variance),
        },
    )
    return shift
