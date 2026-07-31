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

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

PDF_REPORT_ROW_LIMIT = 1000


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
}

def format_type(t):
    return TYPE_MAP.get(str(t).lower(), str(t).capitalize())


# Optimized business reference bulk resolver
def bulk_resolve_references(transactions):
    po_ids = []
    sale_ids = []
    return_ids = []
    for tx in transactions:
        if tx.reference_id:
            ref_type = str(tx.reference_type).lower()
            if ref_type == "purchase_order":
                po_ids.append(tx.reference_id)
            elif ref_type == "sale":
                sale_ids.append(tx.reference_id)
            elif ref_type == "return":
                return_ids.append(tx.reference_id)
                
    po_map = {}
    if po_ids:
        from inventory.models import PurchaseOrder
        po_map = {po.id: po.order_no for po in PurchaseOrder.objects.filter(id__in=po_ids)}
        
    sale_map = {}
    if sale_ids:
        from pos.models import Sale
        sale_map = {s.id: s.receipt_no for s in Sale.objects.filter(id__in=sale_ids)}
        
    return_map = {}
    if return_ids:
        from pos.models import Return
        return_map = {
            r.id: (f"R-{r.sale.receipt_no}" if r.sale and r.sale.receipt_no else f"R-{str(r.id)[:8]}")
            for r in Return.objects.select_related("sale").filter(id__in=return_ids)
        }
        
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
        else:
            res[tx.id] = "-"
    return res


def get_pdf_layout(title, headers):
    if title == "Stock on Hand":
        return [80, 184, 80, 50, 55, 55], False
    elif title == "Stock Movements":
        return [125, 75, 85, 251, 75, 140], True
    elif title == "Sales":
        return [75, 110, 136, 65, 40, 65, 55, 95, 45, 65], True
    elif title == "Returns":
        if len(headers) == 9:
            return [110, 65, 70, 90, 100, 136, 65, 50, 65], True
        else:
            return [125, 85, 85, 140, 216, 100], True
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

    story = [Paragraph(title, title_style)]
    if subtitle:
        story.append(Paragraph(subtitle, subtitle_style))
    story.append(Spacer(1, 8))

    col_types = []
    for h in headers:
        hl = h.lower()
        if "date" in hl:
            col_types.append("date")
        elif "cost" in hl or "price" in hl or "discount" in hl or "amount" in hl or "refund" in hl or "total" in hl:
            col_types.append("money")
        elif hl in {"qty on hand", "reorder level", "returned quantity", "on hand"}:
            col_types.append("qty")
        elif hl in {"quantity", "qty delta"}:
            col_types.append("qty_delta")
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
                else:
                    val_str = str(val if val is not None else '-')
                
                # Prevent word breaks for non-product short fields
                if t in {"date", "qty", "qty_delta", "money", "text"} and t != "product":
                    val_str = val_str.replace(" ", "\xa0")
                    
                formatted_row.append(Paragraph(val_str, style))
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
    ws.views.sheetView[0].showGridLines = True
    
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
    
    ws['A1'] = title
    ws['A1'].font = title_font
    ws.row_dimensions[1].height = 24
    
    ws['A2'] = subtitle
    ws['A2'].font = subtitle_font
    ws.row_dimensions[2].height = 18
    
    ws.row_dimensions[3].height = 10
    
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = data_border
    ws.row_dimensions[4].height = 26
    
    ws.freeze_panes = "A5"
    
    align_left = Alignment(horizontal='left', vertical='center')
    align_right = Alignment(horizontal='right', vertical='center')
    align_wrap_left = Alignment(horizontal='left', vertical='center', wrap_text=True)
    
    col_types = []
    for h in headers:
        hl = h.lower()
        if "date" in hl:
            col_types.append("date")
        elif "cost" in hl or "price" in hl or "discount" in hl or "amount" in hl or "refund" in hl or "total" in hl:
            col_types.append("money")
        elif hl in {"qty on hand", "reorder level", "returned quantity", "on hand"}:
            col_types.append("qty")
        elif hl in {"quantity", "qty delta"}:
            col_types.append("qty_delta")
        elif "product" in hl:
            col_types.append("product")
        else:
            col_types.append("text")
            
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
                cell.value = format_datetime(value)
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
                cell.value = format_delta_qty(value)
                cell.alignment = align_right
            elif t == "product":
                cell.value = str(value or '')
                cell.alignment = align_wrap_left
            else:
                cell.value = str(value if value is not None else '-')
                cell.alignment = align_left
                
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
        fmt = request.query_params.get("output", "xlsx").lower()
        if fmt not in {"csv", "pdf", "xlsx"}:
            raise exceptions.ValidationError({"detail": "output must be 'csv', 'pdf', or 'xlsx'."})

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
        elif fmt == "xlsx":
            return _xlsx_response(filename, self.title, headers, rows, subtitle=subtitle)

        return _csv_response(filename, headers, rows)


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
        
        fmt = request.query_params.get("output", "xlsx").lower()
        if fmt == "pdf":
            rows_queryset = rows_queryset[:PDF_REPORT_ROW_LIMIT]
            
        tx_list = list(rows_queryset)
        ref_map = bulk_resolve_references(tx_list)
        for tx in tx_list:
            rows.append(
                [
                    tx.created_at,
                    tx.type,
                    tx.product.sku,
                    tx.product.name,
                    tx.qty_delta,
                    tx.reason,
                    ref_map.get(tx.id, "-"),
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
