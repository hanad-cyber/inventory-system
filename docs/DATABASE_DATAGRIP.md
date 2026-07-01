# DataGrip Database Setup

This project uses PostgreSQL for persistent application data.

## 1) Start PostgreSQL

From repository root:

```bash
cd infra
docker compose up -d postgres
```

## 2) Backend Database Configuration

Backend settings are loaded from `backend/.env`.
Create it first:

```bash
cd backend
copy .env.example .env
```

Default `.env.example` values:

- `DB_ENGINE=django.db.backends.postgresql`
- `DB_NAME=inventory_db`
- `DB_USER=postgres`
- `DB_PASSWORD=postgres`
- `DB_HOST=localhost`
- `DB_PORT=5432`

## 3) Run Migrations + Seed

```bash
cd backend
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
```

## 4) Connect DataGrip

Create a PostgreSQL data source with:

- Host: `localhost`
- Port: `5432`
- User: `postgres`
- Password: `postgres`
- Database: `inventory_db`

Test connection, then open schema `public`.

## 5) Useful Tables

- `catalog_product`
- `catalog_supplier`
- `inventory_inventorybalance`
- `inventory_stocktransaction`
- `inventory_adjustmentrequest`
- `pos_sale`
- `pos_saleitem`
- `pos_payment`
- `accounts_user`

## 6) Example SQL

```sql
SELECT id, sku, name, selling_price, is_active
FROM catalog_product
ORDER BY created_at DESC
LIMIT 20;
```
