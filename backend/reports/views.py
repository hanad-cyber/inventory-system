from datetime import date, datetime, time
from io import BytesIO
import re

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from rest_framework import exceptions
from rest_framework.views import APIView

from accounts.permissions import RequirePermission
from catalog.models import Product
from config.date_utils import coerce_datetime
from inventory.models import InventoryBalance, StockTransaction
from pos.models import Return, ReturnItem
from pos.reporting import build_sales_activity

PDF_REPORT_ROW_LIMIT = 1000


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
    page_size = landscape(A4) if len(headers) > 7 else A4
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
        fontSize=18,
        leading=22,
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
    header_style = ParagraphStyle(
        "ReportHeaderCell",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=colors.white,
    )
    cell_style = ParagraphStyle(
        "ReportCell",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#1f2937"),
    )

    story = [Paragraph(title, title_style)]
    if subtitle:
        story.append(Paragraph(subtitle, subtitle_style))
    story.append(Spacer(1, 8))

    if rows:
        table_data = [
            [Paragraph(_stringify(header), header_style) for header in headers],
            *[
                [Paragraph(_stringify(cell), cell_style) for cell in row]
                for row in rows
            ],
        ]
        table = Table(table_data, colWidths=_estimate_col_widths(headers, rows, document.width), repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1d4ed8")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("LEADING", (0, 0), (-1, -1), 10),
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
                cell_style,
            )
        )

    def draw_page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(doc.leftMargin, 10 * mm, f"Generated {timezone.localtime(timezone.now()).strftime('%Y-%m-%d %H:%M %Z')}")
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


def _csv_response(filename, headers, rows):
    import csv

    def safe_cell(value):
        text = _stringify(value)
        if text.startswith(("=", "+", "-", "@")):
            return f"'{text}"
        return text

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([safe_cell(value) for value in row])
    return response


class BaseReportView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "view_reports"

    filename = "report"
    title = "Report"

    def get_headers_and_rows(self, request):
        raise NotImplementedError

    def get(self, request):
        fmt = request.query_params.get("output", "csv").lower()
        if fmt not in {"csv", "pdf"}:
            raise exceptions.ValidationError({"detail": "output must be either 'csv' or 'pdf'."})

        request.report_product = _resolve_product(request)
        request.report_start = None
        request.report_end = None
        headers, rows, subtitle = self.get_headers_and_rows(request)
        filename = _download_filename(
            self.filename,
            fmt,
            product=request.report_product,
            start=request.report_start,
            end=request.report_end,
        )

        if fmt == "pdf":
            return _pdf_response(filename, self.title, headers, rows, subtitle=subtitle)

        return _csv_response(filename, headers, rows)


class StockOnHandReportView(BaseReportView):
    filename = "stock_on_hand"
    title = "Stock on Hand"

    def get_headers_and_rows(self, request):
        product = request.report_product
        headers = ["SKU", "Product", "Category", "Qty On Hand", "Reorder Level", "Average Cost"]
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

        headers = ["Date", "Type", "SKU", "Product", "Qty Delta", "Reason", "Reference"]
        rows = []
        rows_queryset = queryset.order_by("-created_at")
        if request.query_params.get("output", "csv").lower() == "pdf":
            rows_queryset = rows_queryset[:PDF_REPORT_ROW_LIMIT]
        for tx in rows_queryset:
            rows.append(
                [
                    tx.created_at.isoformat(),
                    tx.type,
                    tx.product.sku,
                    tx.product.name,
                    tx.qty_delta,
                    tx.reason,
                    f"{tx.reference_type}:{tx.reference_id}" if tx.reference_id else tx.reference_type,
                ]
            )

        subtitle = _date_subtitle(start, end, "Latest movement history.")
        return headers, rows, _with_product_subtitle(subtitle, product)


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
        if request.query_params.get("output", "csv").lower() == "pdf":
            rows = rows[:PDF_REPORT_ROW_LIMIT]

        subtitle = _date_subtitle(start, end, "Latest sales activity.")
        return headers, rows, _with_product_subtitle(subtitle, product)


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
                "sale_item__product",
            ).filter(sale_item__product=product)
            if start and end:
                queryset = queryset.filter(return_record__created_at__range=[start, end])
            elif start:
                queryset = queryset.filter(return_record__created_at__gte=start)
            elif end:
                queryset = queryset.filter(return_record__created_at__lte=end)

            headers = [
                "Date",
                "Return ID",
                "Sale Receipt",
                "Cashier",
                "Reason",
                "Product",
                "SKU",
                "Returned Quantity",
                "Product Refund",
            ]
            rows_queryset = queryset.order_by("-return_record__created_at")
            if request.query_params.get("output", "csv").lower() == "pdf":
                rows_queryset = rows_queryset[:PDF_REPORT_ROW_LIMIT]
            rows = [
                [
                    item.return_record.created_at.isoformat(),
                    str(item.return_record_id),
                    item.return_record.sale.receipt_no,
                    item.return_record.cashier.email,
                    item.return_record.reason,
                    item.sale_item.product.name,
                    item.sale_item.product.sku,
                    item.qty,
                    item.line_refund,
                ]
                for item in rows_queryset
            ]
            subtitle = _date_subtitle(start, end, "Latest refund activity.")
            return headers, rows, _with_product_subtitle(subtitle, product)

        queryset = Return.objects.select_related("sale", "cashier")
        queryset = _apply_date_range(queryset, start, end)

        headers = ["Date", "Return ID", "Sale Receipt", "Cashier", "Reason", "Refund Total"]
        rows = []
        rows_queryset = queryset.order_by("-created_at")
        if request.query_params.get("output", "csv").lower() == "pdf":
            rows_queryset = rows_queryset[:PDF_REPORT_ROW_LIMIT]
        for record in rows_queryset:
            rows.append(
                [
                    record.created_at.isoformat(),
                    str(record.id),
                    record.sale.receipt_no,
                    record.cashier.email,
                    record.reason,
                    record.refund_total,
                ]
            )

        return headers, rows, _date_subtitle(
            start,
            end,
            "Latest refund activity.",
        )
