# LMAS frontend (React, Vite, Tailwind CSS, Recharts)

## Run

Start the Django backend first (`python manage.py runserver` in `../backend`), then:

```powershell
cd D:\LMAS\frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign in (demo users: `admin`, `manager`, `storekeeper`, `dispatcher`, password `Lmas@2026`).

In development, Vite forwards every `/api/...` request to `http://127.0.0.1:8000` (see `vite.config.js`).

## Pages

| Page | What it shows |
|---|---|
| Dashboard | KPIs, stockout risk mix (Model 3), stock vs reorder point chart, priority list with suggested orders; managers can run the AI assessment |
| Product detail | Demand history with the 7-day forecast and P10–P90 range (Model 1), lead time (Model 2), reorder policy, risk probabilities (Model 3), stock by location |
| Inventory | Stock on hand (per product or per location and lot), movement ledger, form to record movements (types limited by role) |
| Lot trace | Scan or type a lot number to see its full movement history and where it is now |
| Alerts | Alert inbox with tier and status filters, acknowledge and resolve (alerts are generated in Phase 5) |
| AI models | Registered models, their features and test results; placeholder for Model 4 |
| Products (Admin) | Register and edit products (costs, ABC class, shelf life), link suppliers with price, minimum order and lead time, mark the preferred supplier, deactivate; shows products without a supplier and SKUs new to the AI models |

## Structure

```
src/
  api.js            fetch wrapper: JWT login, token refresh, error messages
  auth.jsx          logged-in user and role checks
  useApi.js         data-loading hook
  components/       Layout (sidebar) and shared UI (tables, panels, badges)
  pages/            one file per page
```
