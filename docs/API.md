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

## POS

- `POST /pos/shift/open`
- `POST /pos/shift/close`
- `POST /pos/sales`
- `POST /pos/returns`
- `GET /pos/receipts/{sale_id}`

## Analytics

- `GET /analytics/dashboard`
- `GET /analytics/cashier`

## Reports

- `GET /reports/stock-on-hand?format=csv|pdf`
- `GET /reports/movements?format=csv|pdf`
- `GET /reports/sales?format=csv|pdf`
- `GET /reports/returns?format=csv|pdf`

## AI Assistant

- `GET /ai/insights`
- `POST /ai/reorder-suggestions`
- `POST /ai/anomaly-check`
- `POST /ai/report-query`
