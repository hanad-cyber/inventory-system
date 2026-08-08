from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Prefetch
from django.utils import timezone

from pos.models import Return, ReturnItem, Sale, SaleItem, SaleStatus


MONEY_STEP = Decimal("0.01")
COMPLETED_SALE_STATUSES = (SaleStatus.PAID, SaleStatus.REFUNDED)
REVENUE_GROUPINGS = {"hour", "day", "month"}


def _money(value):
    return Decimal(value or 0).quantize(MONEY_STEP, rounding=ROUND_HALF_UP)


def _apply_window(queryset, start, end):
    if start is not None:
        queryset = queryset.filter(created_at__gte=start)
    if end is not None:
        queryset = queryset.filter(created_at__lte=end)
    return queryset


def _allocate(total, items):
    total = _money(total)
    subtotal = sum((item.line_total for item in items), Decimal("0"))
    if not items:
        return {}
    if subtotal <= 0:
        return {item.id: Decimal("0.00") for item in items}

    allocations = {}
    allocated = Decimal("0.00")
    for index, item in enumerate(items):
        if index == len(items) - 1:
            value = total - allocated
        else:
            value = _money(total * item.line_total / subtotal)
            allocated += value
        allocations[item.id] = value
    return allocations


def get_return_financials(return_record):
    """Return the distinct financial amounts represented by a completed return.

    ``refund_total`` is always the credit for the returned goods.  It is only
    cash paid back when there is no replacement sale.  An exchange records the
    difference between that credit and the replacement sale separately.
    """
    return_credit = _money(return_record.refund_total)
    replacement_value = _money(
        return_record.exchange_sale.total if return_record.exchange_sale_id else 0
    )
    difference = _money(return_record.customer_difference)
    return {
        "return_credit": return_credit,
        "replacement_value": replacement_value,
        "cash_refund": return_credit if not return_record.exchange_sale_id else max(-difference, Decimal("0.00")),
        "customer_additional_payment": max(difference, Decimal("0.00")),
    }


def _allocate_return_amount(total, items):
    """Allocate an exchange-level amount across its returned merchandise."""
    total = _money(total)
    credit_total = sum((item.line_refund for item in items), Decimal("0.00"))
    if not items or credit_total <= 0:
        return {item.id: Decimal("0.00") for item in items}

    allocations = {}
    allocated = Decimal("0.00")
    for index, item in enumerate(items):
        if index == len(items) - 1:
            amount = total - allocated
        else:
            amount = _money(total * item.line_refund / credit_total)
            allocated += amount
        allocations[item.id] = amount
    return allocations


def _revenue_bucket(moment, grouping):
    local_moment = timezone.localtime(moment)
    if grouping == "hour":
        return local_moment.replace(minute=0, second=0, microsecond=0)
    if grouping == "month":
        return date(local_moment.year, local_moment.month, 1)
    return local_moment.date()


def _revenue_bucket_labels(bucket, grouping):
    if grouping == "hour":
        hour_end = bucket.replace(minute=59)
        start_hour = bucket.strftime("%I").lstrip("0") or "0"
        end_hour = hour_end.strftime("%I").lstrip("0") or "0"
        return {
            "x_label": f"{start_hour} {bucket.strftime('%p')}",
            "period_label": (
                f"{bucket.strftime('%b %d, %Y')}, "
                f"{start_hour}:{bucket.strftime('%M %p')}–"
                f"{end_hour}:{hour_end.strftime('%M %p')}"
            ),
        }
    if grouping == "month":
        return {
            "x_label": bucket.strftime("%b %Y"),
            "period_label": bucket.strftime("%B %Y"),
        }
    return {
        "x_label": bucket.strftime("%b %d"),
        "period_label": bucket.strftime("%b %d, %Y"),
    }


def build_sales_activity(*, start, end, product=None, revenue_grouping="day"):
    if revenue_grouping not in REVENUE_GROUPINGS:
        raise ValueError("Unsupported revenue grouping.")

    sale_items_prefetch = Prefetch(
        "items",
        queryset=SaleItem.objects.select_related("product").order_by("id"),
    )
    sales = list(
        _apply_window(
            Sale.objects.filter(status__in=COMPLETED_SALE_STATUSES),
            start,
            end,
        )
        .select_related("cashier")
        .prefetch_related(sale_items_prefetch)
        .order_by("created_at", "receipt_no")
    )

    return_items_prefetch = Prefetch(
        "items",
        queryset=ReturnItem.objects.select_related(
            "sale_item__product",
            "sale_item__sale",
        ).order_by("id"),
    )
    returns = list(
        _apply_window(Return.objects.filter(status="completed"), start, end)
        .select_related("sale", "cashier", "exchange_sale")
        .prefetch_related(return_items_prefetch)
        .order_by("created_at", "id")
    )

    units_sold = Decimal("0")
    units_returned = Decimal("0")
    gross_revenue = Decimal("0.00")
    return_credit_total = Decimal("0.00")
    cash_refund_total = Decimal("0.00")
    sales_ids = set()
    sales_over_time = defaultdict(
        lambda: {
            "units_sold": Decimal("0"),
            "units_returned": Decimal("0"),
            "sales_revenue": Decimal("0.00"),
        }
    )
    product_totals = defaultdict(
        lambda: {
            "product_id": "",
            "sku": "",
            "name": "",
            "units_sold": Decimal("0"),
            "units_returned": Decimal("0"),
            "sales_revenue": Decimal("0.00"),
        }
    )
    cashier_totals = defaultdict(
        lambda: {
            "cashier": "",
            "sales_count": 0,
            "sales_revenue": Decimal("0.00"),
            "_sale_ids": set(),
        }
    )
    report_rows = []
    included_sale_item_ids = set()
    returns_by_sale_item = defaultdict(
        lambda: {"qty": Decimal("0"), "return_credit": Decimal("0.00"), "cash_refund": Decimal("0.00")}
    )

    for return_record in returns:
        return_items = list(return_record.items.all())
        financials = get_return_financials(return_record)
        cash_refund_allocations = _allocate_return_amount(financials["cash_refund"], return_items)
        for item in return_items:
            if product is not None and item.sale_item.product_id != product.id:
                continue
            returns_by_sale_item[item.sale_item_id]["qty"] += item.qty
            returns_by_sale_item[item.sale_item_id]["return_credit"] += item.line_refund
            returns_by_sale_item[item.sale_item_id]["cash_refund"] += cash_refund_allocations[item.id]
            units_returned += item.qty
            return_credit_total += item.line_refund
            cash_refund_total += cash_refund_allocations[item.id]

            revenue_bucket = _revenue_bucket(return_record.created_at, revenue_grouping)
            sales_over_time[revenue_bucket]["units_returned"] += item.qty
            sales_over_time[revenue_bucket]["sales_revenue"] -= item.line_refund

            key = str(item.sale_item.product_id)
            product_row = product_totals[key]
            product_row.update(
                {
                    "product_id": key,
                    "sku": item.sale_item.product.sku,
                    "name": item.sale_item.product.name,
                }
            )
            product_row["units_returned"] += item.qty
            product_row["sales_revenue"] -= item.line_refund

            cashier_key = str(return_record.cashier_id)
            cashier_row = cashier_totals[cashier_key]
            cashier_row["cashier"] = return_record.cashier.email
            cashier_row["sales_revenue"] -= item.line_refund

        # Older imported records may have a return header without line items.
        # Keep that refund in unfiltered revenue totals without guessing a product.
        if product is None and not return_items and return_record.refund_total:
            return_credit_total += financials["return_credit"]
            cash_refund_total += financials["cash_refund"]
            revenue_bucket = _revenue_bucket(return_record.created_at, revenue_grouping)
            sales_over_time[revenue_bucket]["sales_revenue"] -= financials["return_credit"]
            cashier_key = str(return_record.cashier_id)
            cashier_row = cashier_totals[cashier_key]
            cashier_row["cashier"] = return_record.cashier.email
            cashier_row["sales_revenue"] -= return_record.refund_total

    for sale in sales:
        all_items = list(sale.items.all())
        paid_allocations = _allocate(sale.paid_total, all_items)
        discount_allocations = _allocate(sale.discount, all_items)
        selected_items = [
            item
            for item in all_items
            if product is None or item.product_id == product.id
        ]
        if not selected_items:
            continue

        sales_ids.add(sale.id)
        cashier_key = str(sale.cashier_id)
        cashier_row = cashier_totals[cashier_key]
        cashier_row["cashier"] = sale.cashier.email
        cashier_row["_sale_ids"].add(sale.id)
        revenue_bucket = _revenue_bucket(sale.created_at, revenue_grouping)

        for item in selected_items:
            allocated_paid = paid_allocations.get(item.id, Decimal("0.00"))
            allocated_discount = discount_allocations.get(item.id, Decimal("0.00"))
            returned = returns_by_sale_item[item.id]
            final_amount = allocated_paid - returned["return_credit"]

            units_sold += item.qty
            gross_revenue += allocated_paid
            sales_over_time[revenue_bucket]["units_sold"] += item.qty
            sales_over_time[revenue_bucket]["sales_revenue"] += allocated_paid

            key = str(item.product_id)
            product_row = product_totals[key]
            product_row.update(
                {
                    "product_id": key,
                    "sku": item.product.sku,
                    "name": item.product.name,
                }
            )
            product_row["units_sold"] += item.qty
            product_row["sales_revenue"] += allocated_paid
            cashier_row["sales_revenue"] += allocated_paid
            included_sale_item_ids.add(item.id)

            report_rows.append(
                {
                    "receipt_no": sale.receipt_no,
                    "date": timezone.localtime(sale.created_at).isoformat(),
                    "product": item.product.name,
                    "sku": item.product.sku,
                    "quantity": item.qty,
                    "selling_price": item.unit_price,
                    "discount": allocated_discount,
                    "cashier": sale.cashier.email,
                    "returned_quantity": returned["qty"],
                    "final_amount": final_amount,
                }
            )

    for return_record in returns:
        for item in return_record.items.all():
            if item.sale_item_id in included_sale_item_ids:
                continue
            if product is not None and item.sale_item.product_id != product.id:
                continue
            report_rows.append(
                {
                    "receipt_no": item.sale_item.sale.receipt_no,
                    "date": timezone.localtime(return_record.created_at).isoformat(),
                    "product": item.sale_item.product.name,
                    "sku": item.sale_item.product.sku,
                    "quantity": Decimal("0"),
                    "selling_price": item.sale_item.unit_price,
                    "discount": Decimal("0.00"),
                    "cashier": return_record.cashier.email,
                    "returned_quantity": item.qty,
                    "final_amount": -item.line_refund,
                }
            )

    best_selling = []
    for row in product_totals.values():
        row["net_units_sold"] = row["units_sold"] - row["units_returned"]
        row["sales_revenue"] = _money(row["sales_revenue"])
        best_selling.append(row)
    best_selling.sort(
        key=lambda row: (row["net_units_sold"], row["sales_revenue"]),
        reverse=True,
    )

    sales_by_cashier = []
    for row in cashier_totals.values():
        row["sales_count"] = len(row.pop("_sale_ids"))
        row["sales_revenue"] = _money(row["sales_revenue"])
        sales_by_cashier.append(row)
    sales_by_cashier.sort(key=lambda row: row["sales_revenue"], reverse=True)

    trend = []
    for bucket, values in sorted(sales_over_time.items()):
        revenue = _money(values["sales_revenue"])
        trend.append({
            "day": bucket,
            "period_start": bucket,
            "grouping": revenue_grouping,
            **_revenue_bucket_labels(bucket, revenue_grouping),
            "units_sold": values["units_sold"],
            "units_returned": values["units_returned"],
            "net_units_sold": values["units_sold"] - values["units_returned"],
            "sales_revenue": revenue,
            "amount_minor": int(revenue * 100),
        })

    return {
        "summary": {
            "sales_count": len(sales_ids),
            "units_sold": units_sold,
            "units_returned": units_returned,
            "net_units_sold": units_sold - units_returned,
            "return_credits": _money(return_credit_total),
            "cash_refunds": _money(cash_refund_total),
            "sales_revenue": _money(gross_revenue - return_credit_total),
        },
        "sales_over_time": trend,
        "best_selling_products": best_selling[:10],
        "sales_by_cashier": sales_by_cashier,
        "report_rows": sorted(
            report_rows,
            key=lambda row: (row["date"], row["receipt_no"], row["sku"]),
            reverse=True,
        ),
    }
