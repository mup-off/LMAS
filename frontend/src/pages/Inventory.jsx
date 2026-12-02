import { Plus } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, apiAll } from "../api";
import { useAuth } from "../auth";
import {
  Button, ErrorNote, Field, Loading, PageHeader, Panel, Pill, Segmented, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";
import { useLiveReload } from "../live";

// from / to requirement and allowed roles per movement type (mirrors the backend; Admin may do all).
// Count corrections go through the Adjustments page, not a direct ADJUST movement.
const TYPES = {
  RECEIVE: { from: false, to: true, roles: ["STOREKEEPER"], hint: "Goods arrive at the receiving dock" },
  PUTAWAY: { from: true, to: true, roles: ["STOREKEEPER"], hint: "Dock → storage bin" },
  TRANSFER: { from: true, to: true, roles: ["STOREKEEPER"], hint: "Bin → bin" },
  PICK: { from: true, to: true, roles: ["STOREKEEPER"], hint: "Bin → dispatch staging" },
  DISPATCH: { from: true, to: false, roles: ["DISPATCHER"], hint: "Leaves the warehouse" },
};
const ALL_TYPES = [...Object.keys(TYPES), "ADJUST"];

export default function Inventory() {
  const { can } = useAuth();
  const canMove = Object.values(TYPES).some((t) => can(...t.roles));
  const TABS = canMove ? ["Stock", "Movements", "Record movement"] : ["Stock", "Movements"];
  const [tab, setTab] = useState("Stock");
  return (
    <>
      <PageHeader code="Stock ledger" title="Inventory"
                  subtitle="Stock on hand is calculated from the movement ledger. Movements cannot be edited or deleted; record a correcting movement instead." />
      <div className="rise mb-5"><Segmented options={TABS.map((t) => [t, t])} value={tab} onChange={setTab} /></div>
      {tab === "Stock" && <StockTab />}
      {tab === "Movements" && <MovementsTab />}
      {tab === "Record movement" && <MovementForm onDone={() => setTab("Movements")} />}
    </>
  );
}

function StockTab() {
  const { can } = useAuth();
  const productLink = (r) => can("MANAGER")
    ? <Link className="font-mono font-semibold text-accent hover:underline" to={`/products/${r.product}`}>{r.product_sku}</Link>
    : <span className="font-mono">{r.product_sku}</span>;
  const [groupBy, setGroupBy] = useState("product");
  const { data, error, loading, reload } = useApi(
    () => api("inventory/stock/", { params: { group_by: groupBy === "product" ? "product" : undefined } }),
    [groupBy],
  );
  useLiveReload(reload);
  const rows = (data || []).map((r, i) => ({ ...r, id: i }));
  return (
    <Panel title="Stock on hand" actions={
      <select className={cx(inputClass, "w-auto py-1")} value={groupBy} onChange={(e) => setGroupBy(e.target.value)}>
        <option value="product">Total per product</option>
        <option value="detail">Per location and lot</option>
      </select>
    }>
      <ErrorNote error={error} />
      {loading ? <Loading /> : (
        <Table rows={rows} empty="No stock recorded."
          columns={groupBy === "product" ? [
            { key: "product_sku", label: "SKU", render: productLink },
            { key: "product_name", label: "Product" },
            { key: "quantity", label: "On hand", align: "right", render: (r) => fmt(r.quantity) },
          ] : [
            { key: "product_sku", label: "SKU", className: "font-mono" },
            { key: "warehouse_code", label: "Warehouse" },
            { key: "location_code", label: "Location", className: "font-mono" },
            { key: "lot_number", label: "Lot", render: (r) => r.lot_number
              ? <Link className="font-mono hover:text-accent" to={`/trace/${r.lot_number}`}>{r.lot_number}</Link> : "—" },
            { key: "expiry_date", label: "Expiry", render: (r) => r.expiry_date || "—" },
            { key: "lot_condition", label: "Condition", render: (r) => r.lot
              ? <LotCondition row={r} canEdit={can("STOREKEEPER")} onChange={reload} /> : "—" },
            { key: "quantity", label: "On hand", align: "right", render: (r) => fmt(r.quantity) },
          ]} />
      )}
    </Panel>
  );
}

function MovementsTab() {
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi(
    () => api("inventory/movements/", { params: { movement_type: type, page } }), [type, page]);
  useLiveReload(reload);
  return (
    <Panel title="Movement ledger" actions={
      <select className={cx(inputClass, "w-auto py-1")} value={type}
              onChange={(e) => { setType(e.target.value); setPage(1); }}>
        <option value="">All types</option>
        {ALL_TYPES.map((t) => <option key={t}>{t}</option>)}
      </select>
    }>
      <ErrorNote error={error} />
      {loading ? <Loading /> : (
        <>
          <Table rows={data?.results} empty="No movements."
            columns={[
              { key: "created_at", label: "Time", className: "font-mono text-xs whitespace-nowrap",
                render: (m) => new Date(m.created_at).toLocaleString() },
              { key: "movement_type", label: "Type", render: (m) => <TypeTag type={m.movement_type} /> },
              { key: "product_sku", label: "SKU", className: "font-mono" },
              { key: "lot_number", label: "Lot", className: "font-mono", render: (m) => m.lot_number || "—" },
              { key: "route", label: "From → To", render: (m) => <MoveRoute m={m} /> },
              { key: "quantity", label: "Qty", align: "right" },
              { key: "reference", label: "Reference", render: (m) => m.reference || m.reason_code || "—" },
              { key: "username", label: "User" },
            ]} />
          <Pager page={page} count={data?.count} onPage={setPage} />
        </>
      )}
    </Panel>
  );
}

const CONDITIONS = [["GOOD", "Good", "low"], ["DAMAGED", "Damaged", "high"], ["QUARANTINE", "Quarantined", "medium"],
                    ["EXPIRED", "Expired", "high"]];

/** Lot condition pill; Warehouse Staff can change it (only Good lots are allocated to customer orders). */
function LotCondition({ row, canEdit, onChange }) {
  const [busy, setBusy] = useState(false);
  const [, label, tone] = CONDITIONS.find((c) => c[0] === (row.lot_condition || "GOOD"));
  if (!canEdit) return <Pill tone={tone}>{label}</Pill>;
  async function change(condition) {
    if (condition === row.lot_condition) return;
    const note = condition === "GOOD" ? "" : window.prompt(`Why is lot ${row.lot_number} ${condition.toLowerCase()}?`);
    if (note === null) return;
    setBusy(true);
    try {
      await api(`inventory/lots/${row.lot}/set-condition/`, { method: "POST", body: { condition, note } });
      onChange();
    } catch (e) {
      window.alert(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <select disabled={busy} value={row.lot_condition || "GOOD"} onChange={(e) => change(e.target.value)}
            title="Only Good lots are allocated to customer orders"
            className={cx("rounded-full border-0 px-2.5 py-0.5 text-xs font-semibold ring-1 ring-line outline-none",
                          { low: "bg-low-soft text-low", high: "bg-high-soft text-high", medium: "bg-medium-soft text-medium" }[tone])}>
      {CONDITIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
}

// What is on the other side when a movement has no warehouse location there.
const OUTSIDE_FROM = { RECEIVE: "Supplier", ADJUST: "Stock found" };
const OUTSIDE_TO = { DISPATCH: "Customer", ADJUST: "Written off" };

/** "From → To" for a movement, naming the outside party (supplier, customer, count correction). */
export function MoveRoute({ m }) {
  const end = (code, outside) => code
    ? <span className="font-mono text-xs">{code}</span>
    : <span className="rounded-md bg-field px-1.5 py-0.5 text-xs font-medium text-muted italic ring-1 ring-line">{outside || "—"}</span>;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      {end(m.from_location_code, OUTSIDE_FROM[m.movement_type])}
      <span className="text-muted">→</span>
      {end(m.to_location_code, OUTSIDE_TO[m.movement_type])}
    </span>
  );
}

export function TypeTag({ type }) {
  const color = { RECEIVE: "bg-low-soft text-low", DISPATCH: "bg-accent-soft text-ink", ADJUST: "bg-medium-soft text-medium" }[type]
    || "bg-field text-ink ring-1 ring-line";
  return <span className={cx("rounded-full px-2.5 py-0.5 font-mono text-[11px] font-semibold", color)}>{type}</span>;
}

function Pager({ page, count, onPage }) {
  const pages = Math.max(1, Math.ceil((count || 0) / 50));
  if (pages <= 1) return null;
  return (
    <div className="mt-4 flex items-center justify-end gap-2 text-sm text-muted">
      <Button variant="ghost" disabled={page <= 1} onClick={() => onPage(page - 1)}>Prev</Button>
      <span>{page} / {pages}</span>
      <Button variant="ghost" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
    </div>
  );
}

function MovementForm({ onDone }) {
  const { user, can } = useAuth();
  const lists = useApi(async () => {
    const [products, locations] = await Promise.all([apiAll("products/"), apiAll("locations/")]);
    return { products, locations };
  });
  const allowedTypes = Object.entries(TYPES).filter(([, t]) => can(...t.roles)).map(([k]) => k);
  const [form, setForm] = useState({
    movement_type: allowedTypes[0] || "", product: "", lot: "", from_location: "", to_location: "",
    quantity: "", reference: "",
  });
  const [lots, setLots] = useState([]);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  useEffect(() => {
    setLots([]);
    if (form.product) apiAll("inventory/lots/", { product: form.product }).then(setLots).catch(() => {});
  }, [form.product]);

  const rule = TYPES[form.movement_type];
  const needsFrom = rule?.from;
  const needsTo = rule?.to;

  const locationOptions = useMemo(() => (lists.data?.locations || []).map((l) => (
    <option key={l.id} value={l.id}>{l.warehouse_code}/{l.code} · {l.kind.toLowerCase()}</option>
  )), [lists.data]);

  if (!allowedTypes.length) return <ErrorNote error={`Your role (${user.role}) cannot record movements.`} />;
  if (lists.loading) return <Loading />;

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await api("inventory/movements/", {
        method: "POST",
        body: {
          movement_type: form.movement_type, product: Number(form.product), quantity: Number(form.quantity),
          lot: form.lot ? Number(form.lot) : null,
          from_location: needsFrom ? Number(form.from_location) : null,
          to_location: needsTo ? Number(form.to_location) : null,
          reference: form.reference,
        },
      });
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel title="Record a stock movement" className="max-w-3xl">
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <Field label="Movement type" hint={rule?.hint}>
          <select className={inputClass} value={form.movement_type} onChange={set("movement_type")}>
            {allowedTypes.map((t) => <option key={t}>{t}</option>)}
          </select>
        </Field>
        <div className="hidden text-sm text-muted sm:block sm:self-end sm:pb-2.5">
          Count corrections? Use <Link to="/adjustments" className="font-semibold text-accent hover:underline">Adjustments</Link>.
        </div>
        <Field label="Product">
          <select className={inputClass} value={form.product} onChange={set("product")} required>
            <option value="">Select…</option>
            {lists.data.products.map((p) => <option key={p.id} value={p.id}>{p.sku} · {p.name}</option>)}
          </select>
        </Field>
        <Field label="Lot" hint="Leave empty for products without lot tracking">
          <select className={inputClass} value={form.lot} onChange={set("lot")}>
            <option value="">No lot</option>
            {lots.map((l) => <option key={l.id} value={l.id}>{l.lot_number}{l.expiry_date ? ` · exp ${l.expiry_date}` : ""}</option>)}
          </select>
        </Field>
        {needsFrom && (
          <Field label="From location">
            <select className={inputClass} value={form.from_location} onChange={set("from_location")} required>
              <option value="">Select…</option>{locationOptions}
            </select>
          </Field>
        )}
        {needsTo && (
          <Field label="To location">
            <select className={inputClass} value={form.to_location} onChange={set("to_location")} required>
              <option value="">Select…</option>{locationOptions}
            </select>
          </Field>
        )}
        <Field label="Quantity">
          <input className={inputClass} type="number" min="1" value={form.quantity} onChange={set("quantity")} required />
        </Field>
        <Field label="Reference" hint="e.g. PO-0001, SO-0042">
          <input className={inputClass} value={form.reference} onChange={set("reference")} />
        </Field>
        <div className="sm:col-span-2">
          <ErrorNote error={error} />
          <Button className="mt-2" disabled={saving}><Plus className="size-4" />{saving ? "Saving…" : "Record movement"}</Button>
        </div>
      </form>
    </Panel>
  );
}
