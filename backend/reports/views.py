from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
import re
from xml.sax.saxutils import escape

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import F, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.dateparse import parse_date
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from rest_framework import exceptions
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import RequirePermission
from catalog.models import Product
from config.date_utils import coerce_datetime
from inventory.models import InventoryBalance, PurchaseOrder, StockTakeSession, StockTakeStatus, StockTransaction
from pos.models import CashierShift, Return, ReturnItem, ReturnStatus, Sale, SaleItem
from pos.reporting import COMPLETED_SALE_STATUSES, build_sales_activity, get_return_financials

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

PDF_REPORT_ROW_LIMIT = 1000


class HasDailyAdminSummaryToken(BasePermission):
    """Allow only the separate, read-only n8n service credential."""

    message = "A valid n8n service token is required."

    def has_permission(self, request, view):
        expected_token = settings.N8N_DAILY_ADMIN_SUMMARY_TOKEN
        supplied_token = request.headers.get("X-N8N-Service-Token", "")
        return bool(
            expected_token
            and supplied_token
            and constant_time_compare(supplied_token, expected_token)
        )


def _daily_summary_window(summary_date):
    """Return UTC-aware boundaries for one configured shop-local calendar day."""
    start = timezone.make_aware(datetime.combine(summary_date, time.min))
    return start, start + timedelta(days=1)


def _summary_quantity(value):
    value = value or Decimal("0")
    return int(value) if value == value.to_integral_value() else str(value)


def _resolve_daily_admin_summary_date(request):
    requested_date = request.query_params.get("date")
    if not requested_date:
        return timezone.localdate()

    summary_date = parse_date(requested_date)
    if summary_date is None:
        raise exceptions.ValidationError({"date": "Use YYYY-MM-DD."})
    return summary_date


def _daily_admin_summary(summary_date):
    """One source of truth for the JSON and PDF daily summary figures."""
    start, end = _daily_summary_window(summary_date)
    completed_sales = Sale.objects.filter(
        status__in=COMPLETED_SALE_STATUSES,
        created_at__gte=start,
        created_at__lt=end,
    )
    completed_returns = Return.objects.filter(
        status=ReturnStatus.COMPLETED,
        created_at__gte=start,
        created_at__lt=end,
    )
    low_stock_products = InventoryBalance.objects.filter(
        product__is_active=True,
        product__reorder_level__gt=0,
        quantity_on_hand__lte=F("product__reorder_level"),
    ).select_related("product").order_by("quantity_on_hand", "product__name")
    # A shift belongs to a report day when it was open at any point during that
    # local day.  This includes an overnight shift, rather than only shifts
    # whose opening or closing timestamp happened to fall inside the day.
    daily_shift_filter = Q(opened_at__lt=end) & (
        Q(closed_at__isnull=True) | Q(closed_at__gte=start)
    )
    daily_shifts = CashierShift.objects.filter(daily_shift_filter).select_related("cashier").order_by("opened_at")

    # For today's live report, "open" means open at the time it is generated.
    # For a historical report, it means the shift was open at the end of the
    # requested business day.  This keeps JSON counts and PDF status rows
    # consistent for date-filtered reports.
    shift_status_at = timezone.now() if summary_date == timezone.localdate() else end
    open_shifts = daily_shifts.filter(
        Q(closed_at__isnull=True) | Q(closed_at__gt=shift_status_at)
    )

    gross_revenue = completed_sales.aggregate(total=Sum("total"))["total"] or Decimal("0")
    completed_refunds = sum(
        (get_return_financials(return_record)["cash_refund"] for return_record in completed_returns.select_related("exchange_sale")),
        Decimal("0.00"),
    )
    items_sold = SaleItem.objects.filter(sale__in=completed_sales).aggregate(total=Sum("qty"))["total"]
    net_revenue = (gross_revenue - completed_refunds).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return {
        "data": {
            "date": summary_date.isoformat(),
            "revenue": f"{net_revenue:.2f}",
            "transactions": completed_sales.count(),
            "items_sold": _summary_quantity(items_sold),
            "returns": completed_returns.count(),
            "low_stock": low_stock_products.count(),
            "open_shifts": open_shifts.count(),
        },
        "start": start,
        "end": end,
        "completed_sales": completed_sales,
        "low_stock_products": low_stock_products,
        "daily_shifts": daily_shifts,
        "open_shifts": open_shifts,
        "shift_status_at": shift_status_at,
    }


class DailyAdminSummaryView(APIView):
    """Compact n8n-only summary of one shop-local business day."""

    authentication_classes = []
    permission_classes = [HasDailyAdminSummaryToken]

    def get(self, request):
        return Response(_daily_admin_summary(_resolve_daily_admin_summary_date(request))["data"])


def _cashier_name(cashier):
    return cashier.get_full_name().strip() or cashier.username or cashier.email


def _daily_admin_warning_lines(summary, summary_date):
    """Only report conditions that are explicitly stored and can be reviewed."""
    warnings = []
    low_stock_count = summary["data"]["low_stock"]
    if low_stock_count:
        warnings.append(f"Needs review: {low_stock_count} active product(s) are at or below their reorder level.")

    for shift in summary["open_shifts"]:
        if summary_date == timezone.localdate():
            warnings.append(f"Warning: {_cashier_name(shift.cashier)}'s cashier shift is still open.")
        else:
            warnings.append(
                f"Needs review: {_cashier_name(shift.cashier)}'s cashier shift was open at the end of the report date."
            )

    closed_daily_shifts = summary["daily_shifts"].filter(closed_at__isnull=False)
    for shift in closed_daily_shifts.filter(variance__lt=0):
        warnings.append(f"Cash shortage detected: {_cashier_name(shift.cashier)} has a ${abs(shift.variance):.2f} variance.")
    for shift in closed_daily_shifts.filter(variance__gt=0):
        warnings.append(f"Cash variance detected: {_cashier_name(shift.cashier)} has a ${shift.variance:.2f} overage. Needs review.")

    stock_takes = StockTakeSession.objects.filter(
        status=StockTakeStatus.COMPLETED,
        completed_at__gte=summary["start"],
        completed_at__lt=summary["end"],
    ).exclude(total_variance_qty=0)
    for stock_take in stock_takes.order_by("completed_at"):
        warnings.append(
            f"Stock difference detected: {stock_take.title} recorded a quantity variance of {format_qty(stock_take.total_variance_qty)}. Needs review."
        )

    return warnings


def _daily_admin_summary_pdf(summary, summary_date):
    """Create a compact, presentation-ready operational PDF."""
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=17 * mm,
        pageCompression=0,
    )
    styles = getSampleStyleSheet()
    company_style = ParagraphStyle(
        "DailyAdminCompany", parent=styles["BodyText"], fontName="Helvetica-Bold",
        fontSize=9, leading=11, textColor=colors.HexColor("#2563EB"),
    )
    title_style = ParagraphStyle(
        "DailyAdminTitle", parent=styles["Heading1"], fontName="Helvetica-Bold",
        fontSize=19, leading=23, textColor=colors.HexColor("#0F172A"), spaceAfter=1,
    )
    metadata_style = ParagraphStyle(
        "DailyAdminMetadata", parent=styles["BodyText"], fontSize=8.5, leading=12,
        alignment=2, textColor=colors.HexColor("#64748B"),
    )
    section_style = ParagraphStyle(
        "DailyAdminSection", parent=styles["Heading2"], fontName="Helvetica-Bold",
        fontSize=11.5, leading=15, textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=10, spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "DailyAdminBody", parent=styles["BodyText"], fontSize=9, leading=12,
        textColor=colors.HexColor("#334155"),
    )
    table_header_style = ParagraphStyle(
        "DailyAdminTableHeader", parent=body_style, fontName="Helvetica-Bold",
        fontSize=8.5, leading=11, textColor=colors.HexColor("#475569"),
    )
    card_label_style = ParagraphStyle(
        "DailyAdminCardLabel", parent=body_style, fontName="Helvetica-Bold",
        fontSize=8, leading=10, textColor=colors.HexColor("#64748B"),
    )
    card_value_style = ParagraphStyle(
        "DailyAdminCardValue", parent=body_style, fontName="Helvetica-Bold",
        fontSize=16, leading=20, textColor=colors.HexColor("#0F172A"),
    )
    warning_style = ParagraphStyle(
        "DailyAdminWarning", parent=body_style, fontSize=8.8, leading=12,
        textColor=colors.HexColor("#92400E"), leftIndent=2,
    )
    status_open_style = ParagraphStyle(
        "DailyAdminStatusOpen", parent=body_style, fontName="Helvetica-Bold",
        fontSize=8, leading=10, alignment=1, textColor=colors.HexColor("#9A3412"),
    )
    status_closed_style = ParagraphStyle(
        "DailyAdminStatusClosed", parent=body_style, fontName="Helvetica-Bold",
        fontSize=8, leading=10, alignment=1, textColor=colors.HexColor("#1D4ED8"),
    )

    def text(value, style=body_style):
        return Paragraph(escape(str(value)), style)

    def compact_table(headers, rows, widths, *, attention_column=None):
        data = [[text(header, table_header_style) for header in headers]]
        data.extend([[text(value) for value in row] for row in rows])
        table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#CBD5E1")),
            ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#E2E8F0")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        if attention_column is not None and len(rows):
            table.setStyle(TableStyle([
                ("BACKGROUND", (attention_column, 1), (attention_column, -1), colors.HexColor("#FFF7ED")),
                ("TEXTCOLOR", (attention_column, 1), (attention_column, -1), colors.HexColor("#9A3412")),
                ("FONTNAME", (attention_column, 1), (attention_column, -1), "Helvetica-Bold"),
            ]))
        return table

    def summary_card(label, value):
        card = Table(
            [[text(label, card_label_style)], [text(value, card_value_style)]],
            colWidths=[39 * mm],
        )
        card.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#DCE5F0")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, 0), 8),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 1),
            ("TOPPADDING", (0, 1), (-1, 1), 0),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 9),
        ]))
        return card

    def draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#E2E8F0"))
        canvas.setLineWidth(0.5)
        canvas.line(doc.leftMargin, 11 * mm, A4[0] - doc.rightMargin, 11 * mm)
        canvas.setFillColor(colors.HexColor("#94A3B8"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(doc.leftMargin, 7 * mm, "Generated automatically by Al-Raxma Inventory System")
        canvas.drawRightString(A4[0] - doc.rightMargin, 7 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    data = summary["data"]
    generated_at = timezone.localtime(timezone.now()).strftime("%d %b %Y, %I:%M %p")
    header = Table(
        [[
            [text("AL-RAXMA ELECTRONICS", company_style), text("Daily Admin Report", title_style)],
            Paragraph(f"Report date: {summary_date.isoformat()}<br/>Generated: {generated_at}", metadata_style),
        ]],
        colWidths=[106 * mm, 73 * mm],
        hAlign="LEFT",
    )
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    divider = Table([[""]], colWidths=[179 * mm], rowHeights=[0.5 * mm], hAlign="LEFT")
    divider.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#CBD5E1"))]))
    story = [
        header,
        Spacer(1, 5 * mm),
        divider,
        Spacer(1, 6 * mm),
    ]
    cards = Table(
        [[
            summary_card("NET REVENUE", f"${data['revenue']}"),
            summary_card("TRANSACTIONS", data["transactions"]),
            summary_card("ITEMS SOLD", data["items_sold"]),
            summary_card("RETURNS", data["returns"]),
        ]],
        colWidths=[44.75 * mm] * 4,
        hAlign="LEFT",
    )
    cards.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 2.8 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.8 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(cards)

    activity = build_sales_activity(start=summary["start"], end=summary["end"], revenue_grouping="day")
    top_products = activity["best_selling_products"][:5]
    story.append(Paragraph("Top 5 selling products", section_style))
    if top_products:
        story.append(compact_table(
            ["Product", "Quantity Sold", "Revenue"],
            [[product["name"], format_qty(product["net_units_sold"]), format_money(product["sales_revenue"])] for product in top_products],
            [105 * mm, 34 * mm, 40 * mm],
        ))
    else:
        story.append(Paragraph("No completed sales for this date.", body_style))

    low_stock_products = list(summary["low_stock_products"][:8])
    story.append(Paragraph("Low-stock products", section_style))
    if low_stock_products:
        story.append(compact_table(
            ["Product", "SKU", "On hand", "Reorder level"],
            [[balance.product.name, balance.product.sku, format_qty(balance.quantity_on_hand), format_qty(balance.product.reorder_level)] for balance in low_stock_products],
            [75 * mm, 43 * mm, 28 * mm, 33 * mm],
            attention_column=2,
        ))
        remaining_low_stock = data["low_stock"] - len(low_stock_products)
        if remaining_low_stock:
            story.append(Paragraph(f"Plus {remaining_low_stock} additional low-stock product(s).", body_style))
    else:
        story.append(Paragraph("No active low-stock products.", body_style))

    daily_shifts = list(summary["daily_shifts"][:8])
    story.append(Paragraph("Cashier shift status", section_style))
    if daily_shifts:
        for shift in daily_shifts:
            shift_status = "Open" if (
                shift.closed_at is None or shift.closed_at > summary["shift_status_at"]
            ) else "Closed"
            status_style = status_open_style if shift_status == "Open" else status_closed_style
            status_background = colors.HexColor("#FFF7ED") if shift_status == "Open" else colors.HexColor("#EFF6FF")
            status_border = colors.HexColor("#FED7AA") if shift_status == "Open" else colors.HexColor("#BFDBFE")
            shift_row = Table(
                [[text(_cashier_name(shift.cashier)), text(shift_status.upper(), status_style)]],
                colWidths=[137 * mm, 42 * mm],
                hAlign="LEFT",
            )
            shift_row.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#F8FAFC")),
                ("BACKGROUND", (1, 0), (1, 0), status_background),
                ("BOX", (0, 0), (-1, -1), 0.45, colors.HexColor("#E2E8F0")),
                ("BOX", (1, 0), (1, 0), 0.45, status_border),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (0, 0), 8),
                ("RIGHTPADDING", (0, 0), (0, 0), 8),
                ("LEFTPADDING", (1, 0), (1, 0), 5),
                ("RIGHTPADDING", (1, 0), (1, 0), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            story.append(shift_row)
            story.append(Spacer(1, 1.5 * mm))
        remaining_shifts = summary["daily_shifts"].count() - len(daily_shifts)
        if remaining_shifts:
            story.append(Paragraph(f"Plus {remaining_shifts} additional cashier shift(s).", body_style))
    else:
        story.append(Paragraph("No cashier shifts were recorded for this report date.", body_style))

    warnings = _daily_admin_warning_lines(summary, summary_date)
    story.append(Paragraph("Important warnings", section_style))
    if warnings:
        warning_rows = [[text(f"• {warning}", warning_style)] for warning in warnings[:8]]
        if len(warnings) > 8:
            warning_rows.append([text(f"• Plus {len(warnings) - 8} additional item(s) needing review.", warning_style)])
        warning_box = Table(warning_rows, colWidths=[179 * mm], hAlign="LEFT")
        warning_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7ED")),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#FCD34D")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(warning_box)
    else:
        no_warning_box = Table([[text("No important warnings today.", body_style)]], colWidths=[179 * mm], hAlign="LEFT")
        no_warning_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#E2E8F0")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        story.append(no_warning_box)

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="daily-admin-summary-{summary_date.isoformat()}.pdf"'
    return response


class DailyAdminSummaryPdfView(APIView):
    authentication_classes = []
    permission_classes = [HasDailyAdminSummaryToken]

    def get(self, request):
        summary_date = _resolve_daily_admin_summary_date(request)
        return _daily_admin_summary_pdf(_daily_admin_summary(summary_date), summary_date)


# Formatting helpers
def format_datetime(value):
    if not value:
        return "-"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except Exception:
            return value
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime("%d %b %Y, %I:%M %p")


def format_money(value):
    if value is None:
        return "-"
    try:
        return f"${float(value):,.2f}"
    except (ValueError, TypeError):
        return value


def format_qty(value):
    if value is None:
        return "-"
    try:
        val = float(value)
        if val.is_integer():
            return int(val)
        return val
    except (ValueError, TypeError):
        return value


def format_delta_qty(value):
    if value is None:
        return "-"
    try:
        val = float(value)
        if val.is_integer():
            val = int(val)
        if val > 0:
            return f"+{val}"
        return str(val)
    except (ValueError, TypeError):
        return value


# Type mappings
TYPE_MAP = {
    "purchase": "Purchase",
    "sale": "Sale",
    "return": "Return",
    "adjustment": "Adjustment",
    "issue": "Issue",
}

def format_type(t):
    return TYPE_MAP.get(str(t).lower(), str(t).capitalize())


def to_local_naive_datetime(value):
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except Exception:
            return None
    if isinstance(value, (date, datetime)):
        if isinstance(value, date) and not isinstance(value, datetime):
            value = datetime.combine(value, time.min)
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return value.replace(tzinfo=None)
    return None


def format_return_ref(return_id):
    if not return_id:
        return "-"
    s = str(return_id).replace("-", "").upper()
    return f"RET-{s[:8]}"


# Optimized business reference bulk resolver
def bulk_resolve_references(transactions):
    po_ids = []
    sale_ids = []
    return_ids = []
    exchange_sale_ids = []
    for tx in transactions:
        if tx.reference_id:
            ref_type = str(tx.reference_type).lower()
            if ref_type == "purchase_order":
                po_ids.append(tx.reference_id)
            elif ref_type == "sale":
                sale_ids.append(tx.reference_id)
            elif ref_type == "return":
                return_ids.append(tx.reference_id)
            elif ref_type == "exchange_sale":
                exchange_sale_ids.append(tx.reference_id)
                
    po_map = {}
    if po_ids:
        po_map = {po.id: po.order_no for po in PurchaseOrder.objects.filter(id__in=po_ids)}
        
    sale_map = {}
    if sale_ids:
        sale_map = {s.id: s.receipt_no for s in Sale.objects.filter(id__in=sale_ids)}
        
    return_map = {}
    if return_ids:
        return_map = {
            r.id: (f"R-{r.sale.receipt_no}" if r.sale and r.sale.receipt_no else f"R-{str(r.id)[:8]}")
            for r in Return.objects.select_related("sale").filter(id__in=return_ids)
        }

    exchange_map = {}
    if exchange_sale_ids:
        # Replacement stock leaves against the replacement Sale, but the
        # original receipt is the useful trace back to the return/exchange.
        exchange_map = {
            record.exchange_sale_id: record.sale.receipt_no
            for record in Return.objects.select_related("sale").filter(exchange_sale_id__in=exchange_sale_ids)
        }
        for sale in Sale.objects.filter(id__in=exchange_sale_ids):
            exchange_map.setdefault(sale.id, sale.receipt_no)
        
    res = {}
    for tx in transactions:
        if not tx.reference_id:
            res[tx.id] = tx.reference_type or "-"
            continue
            
        ref_type = str(tx.reference_type).lower()
        if ref_type == "purchase_order":
            res[tx.id] = po_map.get(tx.reference_id, "-")
        elif ref_type == "sale":
            res[tx.id] = sale_map.get(tx.reference_id, "-")
        elif ref_type == "return":
            res[tx.id] = return_map.get(tx.reference_id, "-")
        elif ref_type == "exchange_sale":
            res[tx.id] = exchange_map.get(tx.reference_id, "-")
        else:
            res[tx.id] = "-"
    return res


def get_pdf_layout(title, headers):
    if title == "Stock on Hand":
        return [80, 184, 80, 50, 55, 55], False
    elif title == "Stock Movements":
        return [125, 60, 80, 196, 50, 110, 130], True
    elif title == "Sales":
        return [75, 110, 136, 65, 40, 65, 55, 95, 45, 65], True
    elif title == "Returns":
        return None, True
    return None, len(headers) > 7


def _resolve_date_window(request):
    """Report-specific date window that allows None defaults."""
    start = coerce_datetime(request.query_params.get("start_date"))
    end = coerce_datetime(request.query_params.get("end_date"), end=True)

    if start and end and start > end:
        raise exceptions.ValidationError({"detail": "start_date cannot be after end_date."})

    return start, end


def _apply_date_range(queryset, start, end):
    if start and end:
        return queryset.filter(created_at__range=[start, end])
    if start:
        return queryset.filter(created_at__gte=start)
    if end:
        return queryset.filter(created_at__lte=end)
    return queryset


def _resolve_product(request):
    product_id = request.query_params.get("product_id")
    if not product_id:
        return None
    try:
        return Product.objects.get(id=product_id)
    except (Product.DoesNotExist, DjangoValidationError, ValueError, TypeError):
        raise exceptions.ValidationError(
            {"product_id": "Select a valid product."}
        )


def _date_subtitle(start, end, default):
    if start and end:
        return f"Filtered range: {start.date().isoformat()} to {end.date().isoformat()}."
    if start:
        return f"Filtered from {start.date().isoformat()}."
    if end:
        return f"Filtered through {end.date().isoformat()}."
    return default


def _with_product_subtitle(subtitle, product):
    if not product:
        return subtitle
    return f"{subtitle} Product: {product.name} ({product.sku})."


def _download_filename(base, output, product=None, start=None, end=None):
    parts = [base]
    if product:
        safe_sku = re.sub(r"[^A-Za-z0-9._-]+", "-", product.sku).strip("-")
        parts.append(safe_sku or str(product.id))
    if start and end:
        parts.append(f"{start.date().isoformat()}_to_{end.date().isoformat()}")
    elif start:
        parts.append(f"from_{start.date().isoformat()}")
    elif end:
        parts.append(f"through_{end.date().isoformat()}")
    return f"{'_'.join(parts)}.{output}"


def _stringify(value):
    if value is None:
        return "-"
    return str(value)


def _estimate_col_widths(headers, rows, available_width):
    if not headers:
        return []

    max_lengths = [len(str(header)) for header in headers]
    for row in rows[:250]:
        for index, value in enumerate(row):
            if index >= len(max_lengths):
                break
            max_lengths[index] = max(max_lengths[index], len(_stringify(value)))

    total = sum(max_lengths) or len(headers)
    widths = [max(available_width * (length / total), 40) for length in max_lengths]
    width_total = sum(widths)
    if width_total > available_width:
        scale = available_width / width_total
        widths = [width * scale for width in widths]
    return widths


def _pdf_response(filename, title, headers, rows, subtitle=""):
    col_widths, is_landscape = get_pdf_layout(title, headers)
    page_size = landscape(A4) if is_landscape else A4
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#64748b"),
    )
    
    cell_left = ParagraphStyle(
        "CellLeft",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#1f2937"),
        alignment=0, # Left
    )
    cell_right = ParagraphStyle(
        "CellRight",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#1f2937"),
        alignment=2, # Right
    )
    header_left = ParagraphStyle(
        "HeaderLeft",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=colors.white,
        alignment=0, # Left
    )
    header_right = ParagraphStyle(
        "HeaderRight",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=colors.white,
        alignment=2, # Right
    )

    # ReportLab paragraphs are XML-like markup.  Product names, SKU notes and
    # reasons are user-entered data, so escape them before rendering instead of
    # letting characters such as "&" turn a valid export into a server error.
    story = [Paragraph(escape(title), title_style)]
    if subtitle:
        story.append(Paragraph(escape(subtitle), subtitle_style))
    story.append(Spacer(1, 8))

    col_types = []
    for h in headers:
        hl = h.lower()
        if "date" in hl:
            col_types.append("date")
        elif any(term in hl for term in ("cost", "price", "discount", "amount", "refund", "total", "credit", "replacement", "value", "pays")):
            col_types.append("money")
        elif hl in {"qty on hand", "reorder level", "returned quantity", "on hand"}:
            col_types.append("qty")
        elif hl in {"quantity", "qty delta"}:
            col_types.append("qty_delta")
        elif hl == "type":
            col_types.append("type")
        elif "product" in hl:
            col_types.append("product")
        else:
            col_types.append("text")

    if rows:
        table_data = []
        
        # Header Row
        header_row = []
        for idx, h in enumerate(headers):
            t = col_types[idx]
            style = header_right if t in {"money", "qty", "qty_delta"} else header_left
            header_row.append(Paragraph(str(h), style))
        table_data.append(header_row)
        
        # Data Rows
        for row in rows:
            formatted_row = []
            for idx, val in enumerate(row):
                t = col_types[idx]
                style = cell_right if t in {"money", "qty", "qty_delta"} else cell_left
                
                if t == "date":
                    val_str = format_datetime(val)
                elif t == "money":
                    val_str = format_money(val)
                elif t == "qty":
                    val_str = str(format_qty(val))
                elif t == "qty_delta":
                    val_str = format_delta_qty(val)
                elif t == "type":
                    val_str = format_type(val)
                else:
                    val_str = str(val if val is not None else '-')
                
                # Prevent word breaks for non-product short fields
                if t in {"date", "qty", "qty_delta", "money", "text"} and t != "product":
                    val_str = val_str.replace(" ", "\xa0")
                    
                formatted_row.append(Paragraph(escape(val_str), style))
            table_data.append(formatted_row)

        if not col_widths:
            col_widths = _estimate_col_widths(headers, rows, document.width)

        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(table)
    else:
        story.append(
            Paragraph(
                "No records were found for the selected filters.",
                cell_left,
            )
        )

    def draw_page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.setFont("Helvetica", 8)
        gen_time = timezone.localtime(timezone.now()).strftime("%d %b %Y, %I:%M %p")
        canvas.drawString(doc.leftMargin, 10 * mm, f"Generated {gen_time}")
        canvas.drawRightString(
            page_size[0] - doc.rightMargin,
            10 * mm,
            f"Page {canvas.getPageNumber()}",
        )
        canvas.restoreState()

    document.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _xlsx_response(filename, title, headers, rows, subtitle=""):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.views.sheetView[0].showGridLines = False
    
    font_family = "Segoe UI"
    title_font = Font(name=font_family, size=16, bold=True, color="0F172A")
    subtitle_font = Font(name=font_family, size=10, italic=True, color="64748B")
    header_font = Font(name=font_family, size=10, bold=True, color="FFFFFF")
    data_font = Font(name=font_family, size=10, color="1E293B")
    
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    
    red_fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    amber_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    
    thin_side = Side(style='thin', color='CBD5E1')
    data_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    
    # Title
    ws['A1'] = title
    ws['A1'].font = title_font
    ws.row_dimensions[1].height = 24
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    ws['A1'].alignment = Alignment(horizontal='left', vertical='center')
    
    # Subtitle
    ws['A2'] = subtitle
    ws['A2'].font = subtitle_font
    ws.row_dimensions[2].height = 18
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
    ws['A2'].alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
    
    ws.row_dimensions[3].height = 10
    
    # Header Row
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = data_border
    ws.row_dimensions[4].height = 26
    
    ws.freeze_panes = "A5"
    
    align_left = Alignment(horizontal='left', vertical='center')
    align_left_no_wrap = Alignment(horizontal='left', vertical='center', wrap_text=False)
    align_right = Alignment(horizontal='right', vertical='center')
    align_wrap_left = Alignment(horizontal='left', vertical='center', wrap_text=True)
    
    col_types = []
    for h in headers:
        hl = h.lower()
        if "date" in hl:
            col_types.append("date")
        elif any(term in hl for term in ("cost", "price", "discount", "amount", "refund", "total", "credit", "replacement", "value", "pays")):
            col_types.append("money")
        elif hl in {"qty on hand", "reorder level", "returned quantity", "on hand"}:
            col_types.append("qty")
        elif hl in {"quantity", "qty delta"}:
            col_types.append("qty_delta")
        elif hl == "type":
            col_types.append("type")
        elif "product" in hl:
            col_types.append("product")
        else:
            col_types.append("text")
            
    # Data Rows
    for row_idx, row in enumerate(rows, 5):
        ws.row_dimensions[row_idx].height = 20
        is_alt = (row_idx % 2 == 0)
        row_fill = alt_fill if is_alt else white_fill
        
        row_highlight_fill = None
        if title == "Stock on Hand" and "On Hand" in headers:
            qty_col_idx = headers.index("On Hand")
            reorder_col_idx = headers.index("Reorder Level") if "Reorder Level" in headers else None
            
            try:
                qty_val = float(row[qty_col_idx])
                reorder_val = float(row[reorder_col_idx]) if reorder_col_idx is not None else 0
                
                if qty_val <= 0:
                    row_highlight_fill = red_fill
                elif qty_val <= reorder_val:
                    row_highlight_fill = amber_fill
            except (ValueError, TypeError):
                pass
                
        for col_idx, value in enumerate(row, 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = data_font
            cell.border = data_border
            cell.fill = row_highlight_fill if row_highlight_fill else row_fill
            
            t = col_types[col_idx - 1]
            if t == "date":
                naive_dt = to_local_naive_datetime(value)
                if naive_dt:
                    cell.value = naive_dt
                    cell.number_format = 'dd mmm yyyy, hh:mm AM/PM'
                else:
                    cell.value = str(value if value is not None else '-')
                cell.alignment = align_left
            elif t == "money":
                try:
                    cell.value = float(value)
                    cell.number_format = '"$"#,##0.00'
                except (ValueError, TypeError):
                    cell.value = value
                cell.alignment = align_right
            elif t == "qty":
                try:
                    val = float(value)
                    cell.value = int(val) if val.is_integer() else val
                    cell.number_format = 'General'
                except (ValueError, TypeError):
                    cell.value = value
                cell.alignment = align_right
            elif t == "qty_delta":
                try:
                    val = float(value)
                    cell.value = int(val) if val.is_integer() else val
                    cell.number_format = '+0.##;-0.##;0'
                except (ValueError, TypeError):
                    cell.value = value
                cell.alignment = align_right
            elif t == "type":
                cell.value = format_type(value)
                cell.alignment = align_left_no_wrap
            elif t == "product":
                cell.value = str(value or '')
                cell.alignment = align_wrap_left
            else:
                cell.value = str(value if value is not None else '-')
                cell.alignment = align_left_no_wrap
                
    # Handle empty report scenario
    if not rows:
        ws.row_dimensions[5].height = 20
        ws.merge_cells(start_row=5, start_column=1, end_row=5, end_column=len(headers))
        cell = ws.cell(row=5, column=1, value="No records found")
        cell.font = Font(name=font_family, size=10, italic=True, color="64748B")
        cell.alignment = Alignment(horizontal='center', vertical='center')
        for col_idx in range(1, len(headers) + 1):
            ws.cell(row=5, column=col_idx).border = data_border
                
    if rows:
        last_col = get_column_letter(len(headers))
        ws.auto_filter.ref = f"A4:{last_col}{4 + len(rows)}"
        
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            if cell.row < 4:
                continue
            val_str = str(cell.value or '')
            max_len = max(max_len, len(val_str))
        header_val = col[3].value
        max_len = max(max_len, len(str(header_val or '')))
        
        t = col_types[col[0].column - 1]
        if t == "product":
            ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 40)
        else:
            ws.column_dimensions[col_letter].width = min(max(max_len + 4, 10), 30)
            
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _csv_response(filename, headers, rows):
    import csv

    def safe_cell(value):
        text = _stringify(value)
        if text.startswith(("=", "+", "-", "@")):
            return "'" + text
        return text

    # A UTF-8 BOM makes non-ASCII product names and notes open correctly in
    # desktop Excel while retaining standard UTF-8 CSV content for other tools.
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")

    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([safe_cell(value) for value in row])
    return response


def _pdf_row_limit_note(request, row_count):
    """Disclose the intentionally bounded PDF detail export.

    Excel and CSV remain complete exports.  PDF detail reports are capped so a
    very large report remains printable and does not exhaust the web worker.
    The user must never receive a silently truncated financial report.
    """
    if (
        request.query_params.get("output", "xlsx").lower() == "pdf"
        and row_count > PDF_REPORT_ROW_LIMIT
    ):
        return (
            f" PDF shows the first {PDF_REPORT_ROW_LIMIT:,} matching rows; "
            "download Excel or CSV for the complete filtered data."
        )
    return ""

class BaseReportView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_reports"

    filename = "report"
    title = "Report"

    def get_headers_and_rows(self, request):
        raise NotImplementedError

    def get_summary(self, request, headers, rows):
        return {"row_count": len(rows)}

    def build_report(self, request):
        request.report_product = _resolve_product(request)
        request.report_start = None
        request.report_end = None
        headers, rows, subtitle = self.get_headers_and_rows(request)
        return headers, rows, subtitle

    def get(self, request):
        fmt = request.query_params.get("output", "xlsx").lower()
        if fmt not in {"csv", "pdf", "xlsx"}:
            raise exceptions.ValidationError({"detail": "output must be 'csv', 'pdf', or 'xlsx'."})

        headers, rows, subtitle = self.build_report(request)
        filename = _download_filename(
            self.filename,
            fmt,
            product=request.report_product,
            start=request.report_start,
            end=request.report_end,
        )

        if fmt == "pdf":
            return _pdf_response(filename, self.title, headers, rows, subtitle=subtitle)
        elif fmt == "xlsx":
            return _xlsx_response(filename, self.title, headers, rows, subtitle=subtitle)

        return _csv_response(filename, headers, rows)


def _preview_key(label):
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_").replace("no_", "number_")


def _preview_value(value):
    if isinstance(value, datetime):
        return timezone.localtime(value).isoformat() if timezone.is_aware(value) else value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


class ReportPreviewView(BaseReportView):
    """Paginated on-screen preview using the same report builder as exports."""

    def get(self, request):
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            page_size = min(max(int(request.query_params.get("page_size", 25)), 1), 100)
        except (TypeError, ValueError):
            raise exceptions.ValidationError({"detail": "page and page_size must be positive integers."})

        headers, rows, subtitle = self.build_report(request)
        keys = [_preview_key(header) for header in headers]
        count = len(rows)
        start = (page - 1) * page_size
        paginated_rows = rows[start:start + page_size]
        results = [
            {key: _preview_value(value) for key, value in zip(keys, row)}
            for row in paginated_rows
        ]
        return Response({
            "title": self.title,
            "subtitle": subtitle,
            "count": count,
            "page": page,
            "page_size": page_size,
            "total_pages": max((count + page_size - 1) // page_size, 1),
            "columns": [{"key": key, "label": label} for key, label in zip(keys, headers)],
            "summary": {key: _preview_value(value) for key, value in self.get_summary(request, headers, rows).items()},
            "filters": {
                "product_id": str(request.report_product.id) if request.report_product else None,
                "product_name": request.report_product.name if request.report_product else None,
                "product_sku": request.report_product.sku if request.report_product else None,
                "start_date": request.report_start.date().isoformat() if request.report_start else None,
                "end_date": request.report_end.date().isoformat() if request.report_end else None,
            },
            "results": results,
        })


class StockOnHandReportView(BaseReportView):
    filename = "stock_on_hand"
    title = "Stock on Hand"

    def get_headers_and_rows(self, request):
        product = request.report_product
        headers = ["SKU", "Product", "Category", "On Hand", "Reorder Level", "Average Cost"]
        rows = []
        queryset = InventoryBalance.objects.select_related("product")
        if product:
            queryset = queryset.filter(product=product)
        for balance in queryset.order_by("product__sku"):
            rows.append(
                [
                    balance.product.sku,
                    balance.product.name,
                    balance.product.category,
                    balance.quantity_on_hand,
                    balance.product.reorder_level,
                    balance.product.avg_cost,
                ]
            )
        return headers, rows, _with_product_subtitle(
            "Current inventory snapshot.",
            product,
        )

    def get_summary(self, request, headers, rows):
        total_quantity = sum((row[3] for row in rows), Decimal("0"))
        total_cost = sum((row[3] * row[5] for row in rows), Decimal("0.00"))
        return {
            "product_count": len(rows),
            "total_quantity_on_hand": total_quantity,
            "total_inventory_cost_value": total_cost,
            "low_stock_count": sum(row[4] > 0 and row[3] <= row[4] for row in rows),
        }


class MovementsReportView(BaseReportView):
    filename = "movements"
    title = "Stock Movements"

    def get_headers_and_rows(self, request):
        start, end = _resolve_date_window(request)
        request.report_start = start
        request.report_end = end
        product = request.report_product
        queryset = StockTransaction.objects.select_related("product")
        queryset = _apply_date_range(queryset, start, end)
        if product:
            queryset = queryset.filter(product=product)

        headers = ["Date", "Type", "SKU", "Product", "Quantity", "Reason", "Reference"]
        rows = []
        rows_queryset = queryset.order_by("-created_at")
        limit_note = _pdf_row_limit_note(request, rows_queryset.count())

        fmt = request.query_params.get("output", "xlsx").lower()
        if fmt == "pdf":
            rows_queryset = rows_queryset[:PDF_REPORT_ROW_LIMIT]
            
        tx_list = list(rows_queryset)
        ref_map = bulk_resolve_references(tx_list)
        for tx in tx_list:
            rows.append(
                [
                    tx.created_at,
                    format_type(tx.type),
                    tx.product.sku,
                    tx.product.name,
                    tx.qty_delta,
                    tx.reason,
                    ref_map.get(tx.id, "-"),
                ]
            )

        subtitle = _date_subtitle(start, end, "Latest movement history.") + limit_note
        return headers, rows, _with_product_subtitle(subtitle, product)

    def get_summary(self, request, headers, rows):
        total_stock_in = sum((row[4] for row in rows if row[4] > 0), Decimal("0"))
        total_stock_out = sum((-row[4] for row in rows if row[4] < 0), Decimal("0"))
        return {
            "movement_count": len(rows),
            "total_stock_in": total_stock_in,
            "total_stock_out": total_stock_out,
            "net_stock_change": total_stock_in - total_stock_out,
        }


class SalesReportView(BaseReportView):
    filename = "sales"
    title = "Sales"

    def get_headers_and_rows(self, request):
        start, end = _resolve_date_window(request)
        request.report_start = start
        request.report_end = end
        product = request.report_product

        activity = build_sales_activity(start=start, end=end, product=product)
        headers = [
            "Receipt No.",
            "Date",
            "Product",
            "SKU",
            "Quantity",
            "Selling Price",
            "Discount",
            "Cashier",
            "Returned Quantity",
            "Final Amount",
        ]
        rows = [
            [
                row["receipt_no"],
                row["date"],
                row["product"],
                row["sku"],
                row["quantity"],
                row["selling_price"],
                row["discount"],
                row["cashier"],
                row["returned_quantity"],
                row["final_amount"],
            ]
            for row in activity["report_rows"]
        ]
        limit_note = _pdf_row_limit_note(request, len(rows))
        if request.query_params.get("output", "csv").lower() == "pdf":
            rows = rows[:PDF_REPORT_ROW_LIMIT]

        subtitle = _date_subtitle(start, end, "Latest sales activity.") + limit_note
        return headers, rows, _with_product_subtitle(subtitle, product)

    def get_summary(self, request, headers, rows):
        gross_sales = sum((row[4] * row[5] for row in rows), Decimal("0.00"))
        discounts = sum((row[6] for row in rows), Decimal("0.00"))
        net_sales = sum((row[9] for row in rows), Decimal("0.00"))
        activity = build_sales_activity(
            start=request.report_start,
            end=request.report_end,
            product=request.report_product,
        )
        return {
            "completed_sale_count": len({row[0] for row in rows if row[4] > 0}),
            "items_sold": sum((row[4] for row in rows), Decimal("0")),
            "gross_sales": gross_sales,
            "discounts": discounts,
            "return_credits": activity["summary"]["return_credits"],
            "cash_refunds": activity["summary"]["cash_refunds"],
            "net_sales": net_sales,
        }


class ReturnsReportView(BaseReportView):
    filename = "returns"
    title = "Returns"

    def get_headers_and_rows(self, request):
        start, end = _resolve_date_window(request)
        request.report_start = start
        request.report_end = end
        product = request.report_product

        if product:
            queryset = ReturnItem.objects.select_related(
                "return_record__sale",
                "return_record__cashier",
                "return_record__exchange_sale",
                "sale_item__product",
            ).filter(
                sale_item__product=product,
                return_record__status=ReturnStatus.COMPLETED,
            )
            if start and end:
                queryset = queryset.filter(return_record__created_at__range=[start, end])
            elif start:
                queryset = queryset.filter(return_record__created_at__gte=start)
            elif end:
                queryset = queryset.filter(return_record__created_at__lte=end)

            headers = [
                "Date",
                "Return Ref",
                "Sale Receipt",
                "Cashier",
                "Reason",
                "Product",
                "SKU",
                "Returned Quantity",
                "Return Credit",
                "Replacement Value",
                "Cash Refund",
                "Customer Pays",
            ]
            rows_queryset = queryset.order_by("-return_record__created_at")
            limit_note = _pdf_row_limit_note(request, rows_queryset.count())
            if request.query_params.get("output", "csv").lower() == "pdf":
                rows_queryset = rows_queryset[:PDF_REPORT_ROW_LIMIT]
            rows = []
            # A product-filtered report uses the selected product's share of a
            # return. This avoids counting an exchange-wide cash refund once
            # for every returned item.
            for item in rows_queryset:
                return_items = list(item.return_record.items.all())
                financials = get_return_financials(item.return_record)
                credit_total = sum((return_item.line_refund for return_item in return_items), Decimal("0.00"))
                proportion = item.line_refund / credit_total if credit_total else Decimal("0.00")
                rows.append([
                    item.return_record.created_at.isoformat(),
                    format_return_ref(item.return_record_id),
                    item.return_record.sale.receipt_no,
                    item.return_record.cashier.email,
                    item.return_record.reason,
                    item.sale_item.product.name,
                    item.sale_item.product.sku,
                    item.qty,
                    item.line_refund,
                    (financials["replacement_value"] * proportion).quantize(Decimal("0.01")),
                    (financials["cash_refund"] * proportion).quantize(Decimal("0.01")),
                    (financials["customer_additional_payment"] * proportion).quantize(Decimal("0.01")),
                ])
            subtitle = _date_subtitle(start, end, "Latest return activity.") + limit_note
            return headers, rows, _with_product_subtitle(subtitle, product)

        queryset = Return.objects.filter(status=ReturnStatus.COMPLETED).select_related("sale", "cashier", "exchange_sale")
        queryset = _apply_date_range(queryset, start, end)

        headers = [
            "Date", "Return Ref", "Sale Receipt", "Cashier", "Reason",
            "Return Credit", "Replacement Value", "Cash Refund", "Customer Pays",
        ]
        rows = []
        rows_queryset = queryset.order_by("-created_at")
        limit_note = _pdf_row_limit_note(request, rows_queryset.count())
        if request.query_params.get("output", "csv").lower() == "pdf":
            rows_queryset = rows_queryset[:PDF_REPORT_ROW_LIMIT]
        for record in rows_queryset:
            financials = get_return_financials(record)
            rows.append(
                [
                    record.created_at.isoformat(),
                    format_return_ref(record.id),
                    record.sale.receipt_no,
                    record.cashier.email,
                    record.reason,
                    financials["return_credit"],
                    financials["replacement_value"],
                    financials["cash_refund"],
                    financials["customer_additional_payment"],
                ]
            )

        return headers, rows, _date_subtitle(
            start,
            end,
            "Latest return activity.",
        ) + limit_note

    def get_summary(self, request, headers, rows):
        if len(headers) == 12:
            return {
                "return_count": len({row[1] for row in rows}),
                "quantity_returned": sum((row[7] for row in rows), Decimal("0")),
                "return_credit": sum((row[8] for row in rows), Decimal("0.00")),
                "exchange_value": sum((row[9] for row in rows), Decimal("0.00")),
                "cash_refunded": sum((row[10] for row in rows), Decimal("0.00")),
                "affected_sales_count": len({row[2] for row in rows}),
            }

        returns = Return.objects.filter(status=ReturnStatus.COMPLETED)
        returns = _apply_date_range(returns, request.report_start, request.report_end)
        return_items = ReturnItem.objects.filter(return_record__in=returns)
        quantity_returned = return_items.aggregate(total=Sum("qty"))["total"] or Decimal("0")
        return {
            "return_count": len(rows),
            "quantity_returned": quantity_returned,
            "return_credit": sum((row[5] for row in rows), Decimal("0.00")),
            "exchange_value": sum((row[6] for row in rows), Decimal("0.00")),
            "cash_refunded": sum((row[7] for row in rows), Decimal("0.00")),
            "affected_sales_count": len({row[2] for row in rows}),
        }


class StockOnHandReportPreviewView(ReportPreviewView, StockOnHandReportView):
    pass


class MovementsReportPreviewView(ReportPreviewView, MovementsReportView):
    pass


class SalesReportPreviewView(ReportPreviewView, SalesReportView):
    pass


class ReturnsReportPreviewView(ReportPreviewView, ReturnsReportView):
    pass
