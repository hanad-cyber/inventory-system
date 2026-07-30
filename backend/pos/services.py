import hashlib
import json
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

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
    IdempotencyKey,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Return,
    ReturnItem,
    Sale,
    SaleItem,
    SaleStatus,
)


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


def _validate_discount_amount(*, subtotal, discount):
    if discount <= 0:
        raise exceptions.ValidationError({"detail": "Discount must be greater than zero."})
    # A free giveaway is a distinct, auditable process. It must not be hidden
    # inside an ordinary sale with no payment.
    if discount >= subtotal:
        raise exceptions.ValidationError(
            {"detail": "Discount must be less than the merchandise subtotal. Free sales are not allowed."}
        )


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
    idempotency_key=None,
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
    discount_amount = Decimal("0.00")
    if discount_approval_id:
        approval = _get_valid_discount_approval(
            approval_id=discount_approval_id,
            cashier=cashier,
            normalized_items=normalized_items,
            subtotal=subtotal,
            tax_amount=tax_amount,
        )
        discount_amount = approval.discount_amount

    total = _money(subtotal - discount_amount)
    if total < Decimal("0.00"):
        raise exceptions.ValidationError({"detail": "Sale total cannot be negative."})
    if total <= 0:
        raise exceptions.ValidationError({"detail": "A normal sale must have a positive total."})
    if not payments_data:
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
            discount_reason=approval.reason if approval else "",
            discount_approved_by=approval.approved_by if approval else None,
            total=total,
            idempotency_key=idempotency_key,
            forced_offline_sync=False,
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
            reason=f"Sale {sale.receipt_no}",
            reference_type="sale",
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
        },
    )

    return sale


@transaction.atomic
def create_return(*, cashier, sale, reason, items_data, idempotency_key=None):
    if idempotency_key:
        existing_return = Return.objects.filter(idempotency_key=idempotency_key).first()
        if existing_return:
            return existing_return
        _reserve_idempotency_key(idempotency_key, "return")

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

    try:
        return_record = Return.objects.create(
            sale=sale,
            cashier=cashier,
            reason=reason,
            refund_total=Decimal("0"),
            idempotency_key=idempotency_key,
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
    sale_item_map = {}
    for item in items_data:
        try:
            sale_item_map[item["sale_item_id"]] = SaleItem.objects.get(id=item["sale_item_id"], sale=sale)
        except SaleItem.DoesNotExist:
            raise exceptions.ValidationError({"detail": f"Sale item with ID {item['sale_item_id']} not found."})
            
    items_data = sorted(items_data, key=lambda x: sale_item_map[x["sale_item_id"]].product_id)

    for item in items_data:
        sale_item = sale_item_map[item["sale_item_id"]]
        qty = item["qty"]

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

        apply_stock_movement(
            product=sale_item.product,
            qty_delta=qty,
            movement_type=StockTransactionType.RETURN,
            performed_by=cashier,
            reason=f"Return for {sale.receipt_no}",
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
