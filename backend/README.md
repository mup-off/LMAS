# LMAS backend (Django REST Framework)

Backend API for the AI-Driven Logistics Management System. The trained models are loaded from `../ai_models`.

## Setup

```powershell
cd D:\LMAS\backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env        # then edit it (see "Database" below)
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py seed_demo          # demo users, 30 products, 120 days of demand, opening stock
.venv\Scripts\python manage.py register_models    # registers and test-loads the 3 models
.venv\Scripts\python manage.py run_ai_pipeline    # Models 1 -> 2 -> reorder policy -> 3 for every product
.venv\Scripts\python manage.py runserver
```

- API docs (Swagger): http://127.0.0.1:8000/api/docs/
- Admin panel: http://127.0.0.1:8000/admin/
- Demo users: `admin`, `manager`, `storekeeper`, `dispatcher`, password `Lmas@2026`

**scikit-learn must stay at 1.6.1.** The models were saved with that version on Kaggle and do not load with newer ones. Retrain or re-save the models if you upgrade it.

## Database

PostgreSQL is used when `POSTGRES_DB` is set in `.env`. Create the database first:

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -c "CREATE DATABASE lmas;"
```

Leave `POSTGRES_DB` empty to use a local SQLite file (`db.sqlite3`) instead.

## Apps

| App | Contents |
|---|---|
| `accounts` | User with role (Admin, Manager, Storekeeper, Dispatcher), JWT login, role permissions |
| `masterdata` | Products, suppliers, supplier products (price, MOQ, promised lead time), warehouses, locations, customers |
| `inventory` | Lots (QR payload `LOT:<number>`), append-only stock movement ledger, stock on hand, lot trace |
| `ai_engine` | Model registry, demand history, Models 1–3, safety stock / reorder point / EOQ, the full AI pipeline |
| `alerts` | Alert inbox (tiers, dedup, acknowledge, resolve); alert generation comes in Phase 5 |

## Main endpoints

| Method | URL | Purpose |
|---|---|---|
| POST | `/api/auth/token/` | Log in (username, password) → access and refresh tokens |
| GET | `/api/auth/me/` | Current user |
| CRUD | `/api/products/`, `/api/suppliers/`, `/api/supplier-products/`, `/api/warehouses/`, `/api/locations/`, `/api/customers/` | Master data (Admin and Manager can write) |
| GET, POST | `/api/inventory/movements/` | Stock ledger (no edit or delete) |
| GET | `/api/inventory/stock/?group_by=product` | Stock on hand (filters: product, location, warehouse, lot) |
| GET | `/api/inventory/lots/{id}/trace/` | Full history of a lot |
| GET | `/api/inventory/lots/by-number/LOT:L-000001/` | Look up a scanned QR code |
| GET | `/api/ai/models/` | Registered models and their metrics |
| POST | `/api/ai/predict/demand/` (also `lead-time`, `risk`) | Call one model with raw features: `{"rows": [{...}]}` |
| POST | `/api/ai/assess/` | Run the full AI workflow for one product (`{"product": id}`) or all |
| GET | `/api/ai/forecasts/`, `/lead-time-estimates/`, `/reorder-policies/`, `/risk-predictions/` | Stored AI results |
| GET | `/api/alerts/`, `/api/alerts/summary/` | Alert inbox; POST `/{id}/acknowledge/` and `/{id}/resolve/` |

## Movement types

| Type | From | To | Roles |
|---|---|---|---|
| RECEIVE | – | receiving dock | Admin, Manager, Storekeeper |
| PUTAWAY | dock | bin | Admin, Manager, Storekeeper |
| TRANSFER | bin | bin | Admin, Manager, Storekeeper |
| PICK | bin | staging | all roles |
| DISPATCH | staging | – | Admin, Manager, Dispatcher |
| ADJUST | bin (decrease) **or** – | – **or** bin (increase) | Admin, Manager, Storekeeper; reason code required |

## Tests

```powershell
.venv\Scripts\python manage.py test
```
