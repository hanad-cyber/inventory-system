# API Summary

Base URL: `/api/v1`

## Auth

- `POST /auth/login`
- `POST /auth/cashier-login`
- `POST /auth/refresh`
- `POST /auth/logout`
- `GET /auth/me`

## Users

- `GET /users`
- `POST /users`
- `PATCH /users/{id}`

## Catalog

- `GET /products`
- `POST /products`
- `PATCH /products/{id}`
- `GET /suppliers`
- `POST /suppliers`
- `PATCH /suppliers/{id}`
- `POST /import/products-csv` (`multipart/form-data`, `file`, optional `commit=true`)

## Inventory

- `GET /transactions`
- `POST /transactions/purchase`
- `POST /transactions/issue`
- `GET /adjustments`
- `POST /adjustments`
- `POST /adjustments/{id}/approve`
- `POST /adjustments/{id}/reject`

## Purchase Orders

- `GET /purchase-orders`
  - Cancelled orders are hidden by default.
  - Use `?status=cancelled` for cancelled orders or `?status=all` for every status.
  - The response includes status summary counts and backend-calculated order totals.
- `POST /purchase-orders`
  - Requires an active supplier, an expected date that is today or later, and at least one item.
  - Each product must be active and unique within the order.
  - Quantities must be positive whole numbers. Unit costs must be greater than zero with at most two decimal places.
- `GET /purchase-orders/{id}`
- `PUT /purchase-orders/{id}` or `PATCH /purchase-orders/{id}` (draft orders only)
  - Replaces the supplier, expected date, notes, and complete item list using the same validation as creation.
  - Item and order totals are recalculated by the backend.
- `DELETE /purchase-orders/{id}` (draft orders only)
- `DELETE /purchase-orders/{id}/lines/{line_id}` (saved draft items only)
- `POST /purchase-orders/{id}/submit` (draft orders only)
- `POST /purchase-orders/{id}/cancel`
  - Ordered orders only. JSON body: `{ "reason": "Supplier cannot fulfil the order." }`
  - The cancellation reason, user, and time are retained.
- `POST /purchase-orders/{id}/receive`
  - Ordered or partially received orders only.
  - JSON body includes a unique `idempotency_key` and `lines` containing `line_id`, positive whole-number `qty_received`, and positive `unit_cost`.
  - A repeated idempotency key returns the existing result without creating duplicate stock movements.
  - The complete receipt is atomic: if any line is invalid, no line is received.

## POS

- `POST /pos/shift/open`
- `POST /pos/shift/close`
- `POST /pos/sales`
- `POST /pos/returns`
- `GET /pos/receipts/{sale_id}`

## Analytics

- `GET /analytics/dashboard?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&product_id={uuid}&revenue_grouping=hour|day|month`
  - Uses Africa/Mogadishu local-day boundaries.
  - Returns live current stock plus shared sales, return, net-unit and revenue totals.
  - `product_id` is an exact product-variant filter; omit it for all products.
  - Revenue bars use the same Decimal-based total as the summary and include integer `amount_minor` values for safe chart rendering.
- `GET /analytics/cashier`

## Reports

- `GET /reports/stock-on-hand?output=csv|pdf`
- `GET /reports/movements?output=csv|pdf&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
- `GET /reports/sales?output=csv|pdf&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&product_id={uuid}`
  - CSV and PDF use the same filters and product-line evidence.
  - Columns: receipt number, date, product, SKU, quantity, selling price, discount, cashier, returned quantity and final amount.
- `GET /reports/returns?output=csv|pdf&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

## Product CSV import

- `POST /products/suggest-sku`
  - Permission: `manage_catalog`
  - JSON body: `{ "name": "iPhone 16 Pro 128GB Black" }`
  - Returns a deterministic SKU suggestion and whether it conflicts with an existing SKU.
- `POST /import/products-csv`
  - Permission: `manage_catalog`
  - Preview: multipart upload with a `.csv` file in `file` and `mode=preview`.
  - Confirm: JSON body with `mode=commit` and the preview `rows`.
  - Confirmation revalidates every row and creates all products in one transaction. Existing products are never updated.
  - Blank SKUs are generated; supplied SKUs are normalized to uppercase with hyphens.
  - Every imported product uses unit `pcs` and starts with stock `0`.
  - Template columns: `product_name,sku,category,selling_price,low_stock_alert`.

## AI Assistant

- `GET /ai/insights`
- `POST /ai/reorder-suggestions`
- `POST /ai/anomaly-check`
- `POST /ai/report-query`
