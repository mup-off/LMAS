# Implementation Plan

**Project:** Design and Development of an AI-Driven Logistics Management System for Inventory Optimization and Workflow Integration

**Timeline:** 16 weeks

---

## 1. Purpose

This plan describes how the system will be built and evaluated. It maps each specific objective to concrete modules, defines the technology stack, data model and AI methods, and sets out a phased schedule with deliverables and an evaluation strategy.

| Objective | Addressed in |
|---|---|
| 1. Integrate inbound, warehouse and outbound workflows with item-level traceability | Section 5.1 |
| 2. Forecast product demand and supplier lead times | Section 5.2 (Models 1 and 2) |
| 3. Calculate dynamic reorder points and safety stock | Section 5.3, evaluated by Model 4 (Section 5.6) |
| 4. Tiered alerts (Critical, Warning, Advisory) with recommended actions | Sections 5.4 (Model 3) and 5.5 (decision engine) |

---

## 2. Technology Stack

| Layer | Technology | Justification |
|---|---|---|
| Backend API | Python, Django REST Framework | Same language as the ML components; built-in authentication, roles and admin panel |
| Database | PostgreSQL | Reliable transactions for the stock ledger |
| Machine learning | pandas, NumPy, scikit-learn (Random Forest), joblib | Random Forest models for demand, lead time and risk; saved with joblib and loaded by the backend |
| Comparison models (optional) | statsmodels (ETS), LightGBM | Used only as benchmarks against the Random Forest models in the evaluation |
| Background jobs | Celery with Redis | Nightly forecasting, reorder-point recalculation and alert scans |
| Frontend | React, Vite, Tailwind CSS, Recharts | Dashboard, forecast charts and alert inbox |
| Real-time updates | WebSockets (Django Channels) | Live stock changes and alerts on screen |
| Traceability | QR codes and barcodes, scanned with a phone camera in the browser | Item-level and lot-level tracking |
| Notifications | In-app, email, and SMS (e.g., Africa's Talking) for Critical alerts | Delivery channel depends on alert tier |
| Deployment | Docker Compose | Whole system starts with one command |

The scikit-learn version used to train the models is pinned in the backend's requirements file, because saved model files must be loaded with the same version.

---

## 3. System Architecture

### 3.1 Overall architecture

```
┌──────────────────────── React Web App ────────────────────────┐
│ Dashboard │ Inbound │ Warehouse │ Outbound │ Forecasts │ Alerts│
└───────────────────────────┬───────────────────────────────────┘
                            │ REST + WebSocket
┌───────────────────────────▼───────────────────────────────────┐
│                  Django REST Framework API                     │
│  Inbound │ Inventory / Ledger │ Outbound │ Authentication & Roles│
└──────┬──────────────────────┬──────────────────────┬──────────┘
       │                      │                      │
┌──────▼──────┐     ┌─────────▼──────────┐   ┌───────▼──────────┐
│ PostgreSQL  │◄────│ AI Service (Celery)│──►│ Decision Engine  │
│ ledger,     │     │ • Model 1: demand  │   │ • ROP / SS / EOQ │
│ orders,     │     │ • Model 2: lead    │   │ • Alert tiers    │
│ forecasts   │     │   time             │   │ • Recommendations│
│             │     │ • Model 3: risk    │   │ • Email/SMS/app  │
└─────────────┘     └────────────────────┘   └──────────────────┘
```

### 3.2 AI workflow

```
        Inventory and supplier data
   (products, daily sales, stock levels, suppliers,
     purchase orders, warehouse movements)
                       │
     ┌─────────────────┼─────────────────┐
     ▼                 ▼                 │
 Model 1           Model 2               │
 Demand forecast   Lead-time estimate    │
     │                 │                 │
     └──────┬──────────┘                 │
            ▼                            │
   Safety stock, reorder point, EOQ ◄────┘
            │
            ▼
 Model 3: Risk classification (High / Medium / Low)
            │
            ▼
   AI inventory decision engine
   (reorder recommendations, risk alerts, priority actions)
            │
            ▼
   Management dashboard (React + Django REST Framework)
   (inventory monitoring, alerts, reports, dispatch)

 Model 4: Inventory policy comparison (offline simulation)
 checks that the AI-driven policy performs better than a fixed policy.
```

### 3.3 Model files

The trained models are stored in `ai_models/` and loaded once when the AI service starts.

| Model | File | Metadata |
|---|---|---|
| Model 1: Demand forecasting | `demand_forecasting_model/demand_forecasting_model.pkl` | `demand_model_metadata.json` |
| Model 2: Supplier lead time | `lead_time_model/supplier_lead_time_model.joblib` | `model_metadata.json` |
| Model 3: Inventory risk | `inventory_risk_model/inventory_risk_classifier.joblib` | `model_metadata.json` |

Each metadata file lists the model's features, target and evaluation results. The AI service checks that incoming data contains every listed feature before calling the model.

---

## 4. Data Model

**Master data**
- `Product`: SKU, name, category, unit cost, holding cost, shelf life, ABC class
- `Supplier`, `SupplierProduct`: price, minimum order quantity, promised lead time
- `Warehouse`, `Location`: zone, aisle, bin
- `Customer`
- `User`: roles Admin, Manager, Storekeeper, Dispatcher

**Inbound**
- `PurchaseOrder`, `POLine`
- `GoodsReceipt` (GRN): status (arrived, accepted), actual arrival date, expected date, delivery note, inspector. The actual arrival date is training data for the lead-time model
- `ReceiptLine`: expected, received (counted), rejected (with reason) and accepted quantities, lot

**Inventory**
- `Lot`: batch number, expiry date, QR code
- `StockMovement`: an append-only ledger. Each row records the movement type (RECEIVE, PUTAWAY, TRANSFER, PICK, DISPATCH, ADJUST), lot, source and destination location, quantity, reference document, user and timestamp. Stock on hand is calculated from this ledger, which provides full traceability.

**Outbound**
- `SalesOrder`, `SOLine`, `PickList`
- `Shipment`: promised and actual delivery dates, status

**AI and alerts**
- `DemandHistory`: daily demand per SKU, with promotion flag
- `ModelVersion`: model name, file path, training date, evaluation metrics
- `Forecast` (Model 1): SKU, forecast date, predicted demand for the next 7 days, P10 and P90 range, model version
- `LeadTimeEstimate` (Model 2): supplier, SKU, predicted lead time, P90 lead time, model version
- `RiskPrediction` (Model 3): SKU, date, risk class (High, Medium, Low), class probabilities, model version
- `ReorderPolicy`: reorder point, safety stock, order quantity, calculation date, method (fixed or dynamic)
- `Alert`: tier, type, related SKU or order, message, recommended action, priority score, status (open, acknowledged, resolved), resolved by
- `PolicySimulationResult` (Model 4): policy, SKU, period, stockout days, fill rate, average inventory, holding cost, ordering cost, total cost

**System**
- `SystemSettings`: service level z per ABC class, default ordering cost, holding cost rate, alert thresholds (overstock days, expiry warning days), escalation hours, adjustment approval threshold, notification channels
- `AuditLog`: user, action (login, create, update, delete, deactivate, approve, reject, run), object, changes, IP address, time
- `AdjustmentRequest`: product, lot, location, direction, quantity, reason code, status (pending, applied, rejected), requested by, reviewed by

### 4.1 User Roles and Permissions

Five staff roles and one external role (Supplier). The Admin can do everything the other roles can. Each permission is enforced by the API on every request, and the interface only shows each role the pages it may open; any other page redirects to the role's home page.

| Role | Responsibilities | Pages |
|---|---|---|
| **Admin** | Manages users and permissions; suppliers, products, warehouses and system settings; can open every module, report and AI analytics view; audit log | All |
| **Logistics Manager** | Monitors overall logistics operations; inventory and logistics dashboards; monitors AI predictions; views and manages alerts; reviews and approves (or rejects) AI replenishment recommendations. Also creates customer orders and allocates them to pick lists, and approves stock adjustments above the threshold | Dashboard, Replenishment, Alerts, AI models, Inventory, Adjustments, Lot trace, Purchase orders (view), Customer orders, Picking (view), Shipments (view) |
| **Warehouse Staff** | Receive products (record arrival), inspect and update received quantities; manage storage locations; record stock movements; pick (by scanning) and pack; update inventory condition (good, damaged, quarantined, expired); request stock adjustments | Picking & packing, Purchase orders (to receive), Inventory, Adjustments, Locations, Lot trace |
| **Procurement Officer** | Manages suppliers and the products they supply (price, minimum order, lead time); creates, approves, cancels and closes purchase orders; reviews supplier delivery performance; views reorder recommendations and turns approved ones into purchase orders | Replenishment, Purchase orders, Suppliers |
| **Dispatch Staff** | Views customer orders; prepares packed orders for dispatch (shipment, carrier, vehicle); records shipments and dispatch; updates delivery status with the actual delivery date | Customer orders (view), Shipments, Lot trace |

| **Supplier** (external) | Uses only the supplier portal, and only for its own company: receives purchase orders (portal and email), accepts or rejects them with a reason, confirms quantities, proposes a different delivery date, sends delivery notices (dispatch date, expected arrival, quantities, tracking, status), and sees what the warehouse received and its own performance record | Supplier portal: Purchase orders, My performance |

**Supplier workflow:**
1. The Admin or Procurement Officer registers the supplier (company, contact person, email, telephone, address, products supplied with price, minimum order and promised lead time). The Admin creates portal accounts for its staff.
2. When Procurement approves a purchase order, the supplier sees it in the portal and receives it by email.
3. The supplier accepts it (confirming the quantity per product and, if needed, proposing another delivery date) or rejects it with a reason. Procurement is emailed and accepts or declines a proposed date.
4. The supplier sends delivery notices: expected dispatch and arrival dates, quantity per product, tracking or delivery note number, and status (preparing, dispatched, in transit, delivered).
5. Warehouse Staff record the arrival against the notice and inspect the goods; the announced, counted, rejected and accepted quantities are kept side by side.
6. The system records the supplier's response and delivery performance (acceptance rate, response time, date changes, on-time rate, delay, fill rate, rejections) and exports actual lead times in Model 2's training format, so the model can be retrained on real deliveries.

**AI replenishment workflow:** after each AI assessment the system proposes an order for every product whose inventory position is at or below its reorder point (or that Model 3 classes as High risk with nothing on order), with quantity Q = max(EOQ, ROP − position + d̄ × L̄), at least the minimum order quantity. The Logistics Manager approves (optionally changing the quantity) or rejects each proposal; the Procurement Officer turns approved proposals into purchase orders, one per supplier.

**Implementation status**

| Area | Status |
|---|---|
| Five roles enforced by the API on every endpoint; pages and menus shown per role | Built |
| Adjustment requests with Manager approval above the threshold | Built |
| System settings used by the safety stock and EOQ calculation | Built |
| Audit log (sign-ins, changes, approvals, AI runs) and switching the active model | Built |
| Purchase orders (create, approve), receiving against a PO with partial receipts, lots with printable QR labels | Built (Phase 2) |
| Sales orders with priority, FEFO/FIFO allocation into pick lists, picking by scanning (camera or handheld scanner) | Built (Phase 2) |
| Shipments: create, dispatch, confirm delivery with the actual date; late-shipment tracking | Built (Phase 2) |
| Lot trace from supplier (PO, receipt, actual lead time) to customer (sales order, shipment, delivery) | Built (Phase 2) |
| Live updates: every stock movement is pushed to open screens over WebSockets | Built (Phase 2) |
| Inventory position (on hand + on order − reserved) on the dashboard and in reorder decisions | Built (Phase 2) |
| One-click recommendations, SMS and email notifications, escalation | Phase 5 |
| Retraining from the interface (models are currently trained on Kaggle and registered with `register_models`) | Future work |
| AI replenishment recommendations: Manager approval, Procurement turns them into purchase orders | Built |
| Packing step before dispatch; lot condition (damaged, quarantined and expired stock is never allocated) | Built |
| Supplier management and delivery performance (on-time rate, delay, fill rate, rejections) | Built |
| Storage location management for Warehouse Staff | Built |
| Supplier portal: PO responses, proposed dates, delivery notices, performance, email notifications | Built |
| Lead-time history export for retraining Model 2 | Built |
| Reports: Model 4 policy comparison | Phases 4 and 6 |

---

## 5. Modules by Objective

### 5.1 Objective 1: Integrated Workflows and Traceability

1. **Inbound:**
   1. The Manager creates a purchase order, choosing the supplier, products and quantities. The expected delivery date is the Manager's date, or the order date plus the supplier's promised lead time.
   2. When the delivery arrives, warehouse staff record its arrival (actual date, delivery note). Stock does not change yet.
   3. Staff inspect the goods: count each product, reject damaged or wrong items with a reason, and enter the lot number and expiry date.
   4. The system compares ordered and received quantities and records the days late, the missing and rejected units, and the actual versus promised lead time. For example, 500 laptops ordered for 5 December and 480 arriving on 7 December are recorded as 2 days late with 20 missing.
   5. Only accepted units are added to stock, as lots with QR labels, which are then put away into bins. Missing and rejected units stay outstanding until they arrive or the Manager closes the order short.
   6. Each supplier's delivery record (on-time rate, average delay, fill rate, rejection rate) is shown to Managers. Its actual lead times are the training data for Model 2.
2. **Warehouse:** move stock between bins, run cycle counts, and make stock adjustments with a required reason code. View stock by location.
3. **Outbound:** create a sales order, allocate stock using FEFO (first-expiry-first-out) or FIFO, generate a pick list, confirm picks by scanning, dispatch, and confirm delivery.
4. **Trace view:** scan a lot to see its full history from supplier to customer.
5. **Real-time dashboard:** every stock movement sends a WebSocket event that updates the dashboard immediately.

### 5.2 Objective 2: Demand and Lead-Time Forecasting

**Data sources**
- A synthetic logistics dataset (products, daily sales, stock levels, suppliers, purchase orders, lead times), generated with a documented generator.
- Optionally, a public demand dataset such as Kaggle *Store Item Demand Forecasting* or *M5* for additional validation.
- Where possible, a small real dataset from a local business.

#### Model 1: Demand forecasting

- **Purpose:** predict total demand for each product over the next 7 days.
- **Algorithm:** Random Forest Regressor.
- **Target:** `actual_demand_next_7_days`.
- **Features:** product ID, product category, promotion flag, current daily demand, lag 1 and lag 7, 7-day and 14-day rolling means, day of week, month, day of year.
- **Baseline:** naive forecast (recent demand carried forward), plus a 7-day moving average.
- **Uncertainty:** a P10 to P90 range, taken from the spread of predictions across the forest's individual trees (or from the validation errors). This range gives the demand standard deviation σ_d used in Section 5.3.
- **Daily demand for formulas:** d̄ = predicted 7-day demand ÷ 7.
- **Optional comparison:** ETS and LightGBM, trained on the same data, to show whether Random Forest is the best choice.

**Current results (test set)**

| Model | MAE | RMSE | WAPE |
|---|---|---|---|
| Random Forest | 63.4 | 78.3 | 27.0% |
| Naive baseline | 92.9 | 114.5 | 39.6% |

Random Forest reduces error by about 32% compared with the baseline.

**Remaining work:** add MASE, add the P10 to P90 range, and run the optional ETS and LightGBM comparison.

#### Model 2: Supplier lead-time prediction

- **Purpose:** predict how many days a supplier will take to deliver an order.
- **Algorithm:** Random Forest Regressor.
- **Target:** `actual_supplier_lead_time_days`, measured from the purchase order date to the goods receipt date.
- **Features:** supplier ID, promised lead time, product ID, product category, promotion flag, order month, order day of week.
- **Validation:** time-based split (trained on orders up to 15 June 2026, tested on later orders).
- **Baselines:** the supplier's promised lead time, and the supplier's historical median.

**Current results (test set)**

| Model | MAE (days) | RMSE (days) | R² |
|---|---|---|---|
| Promised lead time (baseline) | 1.52 | 2.03 | 0.68 |
| Random Forest | 1.66 | 2.14 | 0.64 |
| Historical supplier median | 2.69 | 3.49 | 0.04 |

The current model does not yet beat the promised-lead-time baseline. The following improvements are planned:

1. **New features:** order quantity, and each supplier's average delay (actual minus promised lead time) over its last 5 orders.
2. **Predict the delay rather than the lead time:** the model learns the delay, and the prediction is promised lead time + predicted delay.
3. **P90 lead time:** use quantile regression (scikit-learn `GradientBoostingRegressor` with a quantile loss, or LightGBM) to estimate the P90 lead time. This value is needed for safety stock (σ_L) and for Critical alerts.
4. **Fallback:** if the improved model still does not beat the baseline, the system uses the promised lead time as the point estimate and the model only for the P90 uncertainty. This result is reported honestly in the evaluation.

### 5.3 Objective 3: Dynamic Reorder Points and Safety Stock

Recalculated nightly for each SKU using the latest outputs of Models 1 and 2.

| Quantity | Formula | Source |
|---|---|---|
| Average daily demand d̄ | Model 1 prediction ÷ 7 | Model 1 |
| Demand standard deviation σ_d | From the P10 to P90 range: (P90 − P10) ÷ 2.56, divided by √7 to convert to daily | Model 1 |
| Average lead time L̄ | Predicted lead time | Model 2 |
| Lead-time standard deviation σ_L | (P90 lead time − predicted lead time) ÷ 1.28 | Model 2 |
| Demand during lead time | d̄ × L̄ | |
| Safety stock | SS = z × √( L̄ × σ_d² + d̄² × σ_L² ) | |
| Reorder point | ROP = d̄ × L̄ + SS | |
| Order quantity | EOQ = √( 2 × D × S / H ), rounded up to the supplier's minimum order quantity | |

D is annual demand (d̄ × 365), S the ordering cost per order and H the holding cost per unit per year.

The safety factor z depends on each product's ABC class:

| Class | Target service level | z |
|---|---|---|
| A (high value) | 98% | 2.05 |
| B | 95% | 1.65 |
| C | 90% | 1.28 |

ABC classes are assigned from annual consumption value (A: top 80% of value, B: next 15%, C: last 5%).

Every policy calculation is stored, so the change in reorder points over time can be compared with a fixed reorder point (Model 4).

### 5.4 Model 3: Inventory Risk Classification

- **Purpose:** classify each product's stockout risk as High, Medium or Low, so the decision engine can prioritise alerts.
- **Algorithm:** Random Forest Classifier.
- **Target:** `stockout_risk_label` (High, Medium, Low).
- **Features:** closing stock, predicted demand for the next 7 days (Model 1), lead time (Model 2), safety stock estimate (Section 5.3), days of stock cover, supplier ID, product category, promotion flag.
- **Validation:** GroupShuffleSplit by product ID, so the same product never appears in both the training and test sets.

**Current results (4,000 test records, synthetic data)**

| Metric | Value |
|---|---|
| Accuracy | 99.6% |
| High-risk precision | 0.99 |
| High-risk recall | 0.94 |
| High-risk F1-score | 0.97 |

**Remaining work**

1. **Check the label.** Accuracy this high on synthetic data usually means the label was calculated from the same features the model sees, so the model is relearning a rule. The label will be redefined from the outcome: a product is High risk if a stockout actually occurred within its lead time, Medium if stock fell below safety stock without a stockout, and Low otherwise.
2. **Compare with a rule.** Report the classifier's precision, recall and F1-score next to a simple rule (stock cover shorter than lead time is High risk). The model is useful only if it beats the rule.
3. **Use the real pipeline inputs.** Retrain or validate the model using Model 1's predicted demand and Model 2's predicted lead time instead of actual demand and promised lead time, because those are the values it will receive in production.
4. **Prioritise recall for High risk.** A missed stockout costs more than a false alarm, so the decision threshold for High risk may be lowered to raise recall.

### 5.5 Objective 4: AI Inventory Decision Engine and Tiered Alerts

The decision engine combines the outputs of Models 1 to 3 with the formulas in Section 5.3 to produce reorder recommendations, risk alerts and priority actions. It runs nightly after forecasting, every 15 minutes, and after every stock movement.

*Inventory position* means stock on hand plus stock on order minus stock reserved for customer orders.

**Processing steps for each SKU**

1. Load the latest Model 1 forecast and Model 2 lead-time estimate.
2. Calculate safety stock, reorder point and EOQ (Section 5.3).
3. Run Model 3 to get the risk class and probabilities.
4. Apply the alert rules below and choose a tier.
5. Generate a recommended action and a priority score.

**Mapping risk classes to alert tiers**

| Model 3 class | Default alert tier |
|---|---|
| High | Critical |
| Medium | Warning |
| Low | No stock alert (Advisory alerts can still come from other rules) |

A rule-based check always runs alongside the classifier. If either the rule or the classifier signals a Critical condition, the Critical alert is raised, so a model error cannot hide a real stockout.

**Alert rules**

| Tier | Trigger examples | Example recommended action |
|---|---|---|
| **Critical** | Model 3 predicts High risk; inventory position is below forecast demand over the P90 lead time (stockout expected before a new order can arrive); stock on hand below safety stock; high-priority shipment past its promised date | "Place an urgent order of 340 units from Supplier X (fastest P90 lead time: 4 days)" or "Transfer 120 units from Warehouse B" |
| **Warning** | Model 3 predicts Medium risk; inventory position at or below the reorder point with no open purchase order; supplier delivery expected later than the P90 lead time; more than 90 days of stock cover (overstock) | "Raise a purchase order for 500 units (EOQ)" or "Pause reordering and consider a promotion" |
| **Advisory** | Forecast error rising above a threshold; slow-moving stock; lot expiring within 30 days | "Retrain the forecasting model" or "Prioritise lot L-123 in the next picks" |

**Recommended order quantity:** Q = max(EOQ, ROP − inventory position + d̄ × L̄), rounded up to the supplier's minimum order quantity. The supplier with the shortest P90 lead time is suggested for Critical alerts.

**Prioritisation**
- Priority score = tier weight × financial impact (lost sales value or holding cost) × urgency (days until the problem occurs). Model 3's High-risk probability is used as an extra weight.
- Alerts are listed in order of priority score.
- Duplicate alerts for the same problem are merged into one.
- An unacknowledged Warning escalates to Critical after a set number of hours.
- Critical alerts are also sent by SMS and email.
- Managers can accept a recommendation with one click. For example, "Create PO" opens a pre-filled draft purchase order.

**Dashboard (React, Vite, Tailwind CSS, Recharts)**
- Inventory monitoring: current stock, inventory position and days of cover per SKU.
- Forecast charts: actual demand against Model 1 forecasts with the P10 to P90 range.
- Alert inbox: alerts by tier and priority with recommended actions.
- Reports: reorder-point history, model accuracy and Model 4 policy comparison.
- Dispatch: outbound orders and shipment status.

### 5.6 Model 4: Inventory Policy Comparison

- **Purpose:** show whether the AI-driven policy improves inventory performance compared with a traditional fixed policy. This model is a simulation, not a trained machine learning model.
- **Method:** replay a held-out period of actual daily demand for each SKU, day by day. When the inventory position falls to the reorder point, an order is placed and arrives after the actual lead time recorded in the data.
- **Policies compared:**

| Policy | Reorder point and order quantity |
|---|---|
| A. Fixed policy | Calculated once from historical average demand and the promised lead time; never updated |
| B. Dynamic AI policy | Recalculated weekly from Model 1 and Model 2 outputs (Section 5.3) |
| C. Dynamic AI policy with risk alerts (optional) | Policy B, plus an early order whenever Model 3 predicts High risk |

- **Metrics:** stockout days and stockout frequency; fill rate (service level); average inventory level and value; holding cost; ordering cost; total cost; number of orders placed; overstock days.
- **Ablation:** run Policy B a second time using the promised lead time instead of Model 2, to measure how much Model 2 contributes.
- **Output:** a results table and Recharts charts on the Reports page, stored in `PolicySimulationResult`.

---

## 6. Schedule

| Phase | Weeks | Deliverables |
|---|---|---|
| 0. Analysis and design | 1–2 | Requirements specification, use-case diagrams, entity-relationship diagram, architecture diagram, chosen dataset, code repository and Docker setup |
| 1. Core platform | 3–4 | Login with roles, master data management, stock movement ledger, stock-on-hand queries |
| 2. Workflows (Objective 1) | 5–7 | Inbound, warehouse and outbound modules, QR labels, trace view, live dashboard |
| 3. AI models (Objective 2 and Model 3) | 6–9 (in parallel with Phase 2) | **Done:** synthetic dataset, Model 1 (demand), Model 2 (lead time), Model 3 (risk). **Remaining:** P10 to P90 demand range, improved lead-time model with P90, risk label check and rule comparison, AI service that loads the models, nightly forecasting job |
| 4. Inventory optimisation (Objective 3) | 10–11 | ABC classification, safety stock, reorder point and EOQ engine, policy history, forecast and reorder-point charts, Model 4 policy simulation |
| 5. Decision engine and alerts (Objective 4) | 12–13 | Decision engine combining Models 1 to 3, rules engine, priority scoring, recommendations, alert inbox, email and SMS, escalation, one-click actions |
| 6. Evaluation and testing | 14–15 | Model accuracy results, Model 4 simulation results, automated tests, user acceptance testing with 3–5 users |
| 7. Documentation and presentation | 16 | Final report, user manual, demonstration script, presentation slides |

---

## 7. Evaluation

1. **Model 1, demand forecasting:** MAE, RMSE, WAPE and MASE on a time-based test set, compared with the naive and moving-average baselines (and optionally ETS and LightGBM). Check that about 80% of actual values fall inside the P10 to P90 range.
2. **Model 2, lead time:** MAE, RMSE and R² compared with the promised lead time and the supplier median, plus P90 coverage (about 90% of actual lead times should fall at or below the predicted P90).
3. **Model 3, risk classification:** precision, recall and F1-score per class and a confusion matrix, compared with a rule-based baseline, using outcome-based labels and grouped validation by product.
4. **Model 4, inventory policy comparison:** stockout frequency, fill rate, holding cost, ordering cost and total cost for the fixed and dynamic policies (Section 5.6).
5. **Alert quality:** precision of Critical alerts (share that were real risks) and how far in advance alerts were raised before actual stockouts.
6. **System testing:** unit tests (pytest), integration tests for the full order flow, a basic load test (Locust), and a System Usability Scale (SUS) questionnaire from test users.

---

## 8. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| No access to real company data | Use a documented synthetic generator and a public dataset; seek a small real sample from a local business for validation |
| Results on synthetic data look better than they would on real data (e.g., 99.6% risk accuracy) | Use outcome-based labels, compare with simple rule baselines, and state this limitation in the report |
| Lead-time model does not beat the promised lead time | Add delay-history features and predict the delay; otherwise use the promised lead time with the model's P90 for uncertainty |
| Errors passed from one model to the next (Model 1 and 2 into Model 3) | Validate Model 3 on predicted inputs; keep a rule-based check alongside it for Critical alerts |
| Saved model files fail to load after a library upgrade | Pin the scikit-learn version and record it in each model's metadata |
| New products with little sales history | Use the category-level forecast or a moving average until at least 8 weeks of history exist |
| Scope growing beyond the objectives (route planning, fleet tracking) | Record these as future work; delivery-delay alerts only need promised and actual delivery dates |
| Slow model training | Retrain weekly and forecast nightly; use one model across all SKUs |

---

## 9. Final Deliverables

- Working web system (Django REST Framework backend, React frontend) packaged with Docker, including sample data and a demonstration script
- Four AI components: demand forecasting, supplier lead-time prediction, inventory risk classification, and inventory policy comparison
- Machine learning notebooks showing experiments, baselines and model comparison
- Simulation results comparing fixed and dynamic reorder policies
- Final report: Introduction, Literature Review, Methodology, System Design, Implementation, Results and Evaluation, Conclusion and Future Work
- User manual and API documentation (Swagger)
