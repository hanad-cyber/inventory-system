import csv
import io
from collections import Counter
from decimal import Decimal, InvalidOperation

from .models import Product
from .sku import normalize_sku, suggest_sku


MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_PRODUCT_ROWS = 1000
TEMPLATE_COLUMNS = (
    "product_name",
    "sku",
    "category",
    "selling_price",
    "low_stock_alert",
)
REQUIRED_COLUMNS = {"product_name", "category", "selling_price"}


class ProductCSVError(ValueError):
    pass


def _is_empty_row(row: list[str]) -> bool:
    return not row or all(not str(value).strip() for value in row)


def parse_product_csv(upload) -> list[dict]:
    if not str(getattr(upload, "name", "")).casefold().endswith(".csv"):
        raise ProductCSVError("Choose a CSV file.")
    if upload.size == 0:
        raise ProductCSVError("CSV file is empty.")
    if upload.size > MAX_CSV_BYTES:
        raise ProductCSVError("CSV file must be 2 MB or smaller.")

    try:
        text = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ProductCSVError("CSV file must use UTF-8 encoding.") from exc

    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        parsed_rows = list(reader)
    except csv.Error as exc:
        raise ProductCSVError(f"CSV file is malformed: {exc}.") from exc

    while parsed_rows and _is_empty_row(parsed_rows[-1]):
        parsed_rows.pop()
    if not parsed_rows:
        raise ProductCSVError("CSV file is empty.")

    headers = [header.strip().casefold() for header in parsed_rows[0]]
    if len(headers) != len(set(headers)):
        raise ProductCSVError("CSV contains duplicate column headers.")

    missing_headers = sorted(REQUIRED_COLUMNS - set(headers))
    if missing_headers:
        raise ProductCSVError(
            f"CSV is missing required columns: {', '.join(missing_headers)}."
        )

    data_rows = [
        (row_number, row)
        for row_number, row in enumerate(parsed_rows[1:], start=2)
        if not _is_empty_row(row)
    ]
    if len(data_rows) > MAX_PRODUCT_ROWS:
        raise ProductCSVError(
            f"CSV can contain at most {MAX_PRODUCT_ROWS} product rows."
        )

    rows = []
    for row_number, values in data_rows:
        if len(values) > len(headers):
            rows.append(
                {
                    "row_number": row_number,
                    "product_name": "",
                    "sku": "",
                    "sku_generated": False,
                    "category": "",
                    "selling_price": "",
                    "low_stock_alert": "",
                    "parse_errors": ["Row contains more values than the header."],
                }
            )
            continue

        padded_values = values + [""] * (len(headers) - len(values))
        row = dict(zip(headers, padded_values, strict=True))
        raw_sku = row.get("sku", "").strip()
        product_name = row.get("product_name", "").strip()
        rows.append(
            {
                "row_number": row_number,
                "product_name": product_name,
                "sku": raw_sku or suggest_sku(product_name),
                "sku_generated": not bool(raw_sku),
                "category": row.get("category", "").strip(),
                "selling_price": row.get("selling_price", "").strip(),
                "low_stock_alert": row.get("low_stock_alert", "").strip(),
                "parse_errors": [],
            }
        )
    return rows


def _normalize_name(value: str) -> str:
    return " ".join((value or "").split()).casefold()


def _validate_money(value: str) -> tuple[str, str | None]:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return str(value), "Selling Price must be a valid number."
    if not amount.is_finite():
        return str(value), "Selling Price must be a valid number."
    if amount < 0:
        return str(value), "Selling Price must be zero or greater."
    if amount.as_tuple().exponent < -2:
        return str(value), "Selling Price can have at most two decimal places."
    if len(amount.as_tuple().digits) + max(amount.as_tuple().exponent, 0) > 12:
        return str(value), "Selling Price is too large."
    return f"{amount:.2f}", None


def _validate_low_stock(value: str) -> tuple[str, str | None]:
    if value in (None, ""):
        return "0", None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return str(value), "Low-Stock Alert must be a whole number of zero or greater."
    if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
        return str(value), "Low-Stock Alert must be a whole number of zero or greater."
    if len(amount.as_tuple().digits) + max(amount.as_tuple().exponent, 0) > 10:
        return str(value), "Low-Stock Alert is too large."
    return str(int(amount)), None


def validate_import_rows(rows: list[dict]) -> dict:
    if not isinstance(rows, list):
        raise ProductCSVError("Products must be provided as a list.")
    if len(rows) > MAX_PRODUCT_ROWS:
        raise ProductCSVError(
            f"Import can contain at most {MAX_PRODUCT_ROWS} product rows."
        )
    if not rows:
        raise ProductCSVError("No product rows were found.")

    existing_skus = {
        sku.casefold(): sku
        for sku in Product.objects.values_list("sku", flat=True)
    }
    existing_names = {
        _normalize_name(name)
        for name in Product.objects.values_list("name", flat=True)
    }

    validated_rows = []
    for index, source in enumerate(rows, start=2):
        if not isinstance(source, dict):
            source = {}
        try:
            row_number = int(source.get("row_number", index))
        except (TypeError, ValueError):
            row_number = index

        product_name = " ".join(str(source.get("product_name", "")).split())
        category = str(source.get("category", "")).strip()
        sku = str(source.get("sku", "")).strip()
        sku_generated = bool(source.get("sku_generated", False))
        parse_errors = source.get("parse_errors", [])
        errors = (
            [str(error) for error in parse_errors]
            if isinstance(parse_errors, list)
            else ["Row contains invalid validation data."]
        )
        warnings = []

        if not product_name:
            errors.append("Product Name is required.")
        elif len(product_name) > 255:
            errors.append("Product Name must be 255 characters or fewer.")

        if not category:
            errors.append("Category is required.")
        elif len(category) > 120:
            errors.append("Category must be 120 characters or fewer.")

        if not sku:
            sku = suggest_sku(product_name)
            sku_generated = True
        normalized_sku = normalize_sku(sku)
        if not sku:
            errors.append("SKU is required.")
        elif len(sku) > 64 or len(normalized_sku) > 64:
            errors.append("SKU must be 64 characters or fewer.")
        elif not normalized_sku:
            errors.append("SKU must contain letters or numbers.")
        else:
            sku = normalized_sku

        selling_price, price_error = _validate_money(
            str(source.get("selling_price", "")).strip()
        )
        if price_error:
            errors.append(price_error)

        low_stock_alert, low_stock_error = _validate_low_stock(
            str(source.get("low_stock_alert", "")).strip()
        )
        if low_stock_error:
            errors.append(low_stock_error)

        if normalized_sku and normalized_sku.casefold() in existing_skus:
            errors.append(f"SKU {normalized_sku} already exists.")

        normalized_name = _normalize_name(product_name)
        if normalized_name and normalized_name in existing_names:
            warnings.append("A product with this name may already exist.")

        validated_rows.append(
            {
                "row_number": row_number,
                "product_name": product_name,
                "sku": sku,
                "sku_generated": sku_generated,
                "category": category,
                "selling_price": selling_price,
                "low_stock_alert": low_stock_alert,
                "errors": errors,
                "warnings": warnings,
            }
        )

    sku_counts = Counter(
        row["sku"].casefold()
        for row in validated_rows
        if row["sku"]
    )
    name_counts = Counter(
        _normalize_name(row["product_name"])
        for row in validated_rows
        if row["product_name"]
    )
    for row in validated_rows:
        if row["sku"] and sku_counts[row["sku"].casefold()] > 1:
            row["errors"].append(f"SKU {row['sku']} appears more than once in this CSV.")
        normalized_name = _normalize_name(row["product_name"])
        if normalized_name and name_counts[normalized_name] > 1:
            row["warnings"].append("Another row has the same product name.")

        row["errors"] = list(dict.fromkeys(row["errors"]))
        row["warnings"] = list(dict.fromkeys(row["warnings"]))
        row["status"] = (
            "error"
            if row["errors"]
            else "warning"
            if row["warnings"]
            else "valid"
        )

    valid_count = sum(not row["errors"] for row in validated_rows)
    return {
        "rows": validated_rows,
        "valid_count": valid_count,
        "has_errors": valid_count != len(validated_rows),
    }
