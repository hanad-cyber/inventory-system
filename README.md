# Al-raxma Inventory System

Modern inventory management web application with separate cashier portal, AI inventory insights, and advanced analytics.

## Tech Stack

- Frontend: Next.js 16, TypeScript, Tailwind CSS v4, Recharts
- Backend: Django 6, Django REST Framework, SimpleJWT (HttpOnly cookies)
- Database: PostgreSQL (SQLite fallback for local quick start)
- Async: Celery + Redis

## Monorepo Layout

- `frontend/` Next.js web app
- `backend/` Django API service
- `docs/` product and integration docs
- `infra/` docker compose for local infrastructure services

## Quick Start

### 0) Infrastructure (PostgreSQL + Redis)

```bash
cd infra
docker compose up -d
```

### 1) Backend

```bash
cd backend
python -m pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 0.0.0.0:8000
```

Backend now reads `backend/.env` automatically.

### 2) Frontend

```bash
cd frontend
npm install
npm run dev
```

Optionally create `frontend/.env.local` (the defaults already work):

```env
# Relative path — requests go through the Next.js rewrite proxy in next.config.ts
NEXT_PUBLIC_API_URL=/api/v1
# Only change the proxy target if Django runs on a non-default address
INTERNAL_API_PROXY_TARGET=http://127.0.0.1:8000
```

### Database Access (DataGrip)

Use PostgreSQL connection details:

- Host: `localhost`
- Port: `5432`
- Database: `inventory_db`
- User: `postgres`
- Password: `postgres`

Detailed guide: `docs/DATABASE_DATAGRIP.md`

## Demo Credentials

All seeded users use password: `StrongPass123!`

- admin: `admin@example.com`
- manager: `manager@example.com`
- clerk: `clerk@example.com`
- cashier: `cashier@example.com` (PIN `1234`)

## Core Routes

- `/login` workspace login
- `/cashier-login` cashier + PIN login
- `/dashboard`
- `/cashier`
- `/products`
- `/suppliers`
- `/inventory/movements`
- `/inventory/adjustments`
- `/analytics`
- `/reports`
- `/settings/users`

## Validation Status

Backend:

- `python manage.py check` passes
- `python manage.py test` passes

Frontend:

- `npm run lint` passes
- `npm run build` passes

## Image Assets

See `docs/IMAGE_ASSETS.md` for exact replacement paths.
