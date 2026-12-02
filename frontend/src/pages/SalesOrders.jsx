import { ArrowLeft, Boxes, Plus, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiAll } from "../api";
import { useAuth } from "../auth";
import LinesEditor from "../components/LinesEditor";
import {
  Button, ErrorNote, SidePanel, Field, Loading, PageHeader, Panel, Pill, PRIORITY_TONE, Segmented, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

export const SO_TONE = {
  DRAFT: "muted", ALLOCATED: "accent", PICKED: "medium", PACKED: "medium", SHIPPED: "dark", DELIVERED: "low", CANCELLED: "high",
};

function isLate(so) {
  return !["DELIVERED", "CANCELLED"].includes(so.status) && so.promised_date < new Date().toISOString().slice(0, 10);
}

export default function SalesOrders() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [status, setStatus] = useState("");
  const [creating, setCreating] = useState(false);
  const list = useApi(() => api("outbound/sales-orders/", { params: { status } }), [status]);

  return (
    <>
      <PageHeader code="Outbound" title="Customer orders"
        subtitle="Customer orders. Allocating an order reserves stock first-expiry-first-out and creates a pick list for the warehouse."
        actions={can("MANAGER") && <Button variant="accent" onClick={() => setCreating(true)}><Plus className="size-4" />New sales order</Button>} />
      <div className={cx("grid gap-5", creating && "2xl:grid-cols-[minmax(0,1fr)_500px]")}>
        <Panel title="Orders" actions={<Segmented value={status} onChange={setStatus} options={[
          ["", "All"], ["DRAFT", "Draft"], ["ALLOCATED", "Picking"], ["PICKED", "Packing"], ["PACKED", "Ready"], ["SHIPPED", "Shipped"], ["DELIVERED", "Delivered"],
        ]} />}>
          <ErrorNote error={list.error} />
          {list.loading ? <Loading /> : (
            <Table rows={list.data?.results} onRowClick={(so) => navigate(`/sales-orders/${so.id}`)} empty="No sales orders here."
              columns={[
                { key: "number", label: "SO", render: (so) => <span className="pl-1.5 font-mono font-semibold">{so.number}</span> },
                { key: "customer_name", label: "Customer" },
                { key: "priority", label: "Priority", render: (so) => <Pill tone={PRIORITY_TONE[so.priority]}>{so.priority.toLowerCase()}</Pill> },
                { key: "items", label: "Items", className: "text-sm", render: (so) => so.lines.map((l) => `${l.product_sku} × ${l.quantity}`).join(", ") },
                { key: "promised_date", label: "Promised", render: (so) => (
                  <span className={cx("font-mono text-xs", isLate(so) && "font-semibold text-high")}>{so.promised_date}{isLate(so) && " · late"}</span>
                ) },
                { key: "status", label: "Status", render: (so) => <Pill tone={SO_TONE[so.status]}>{so.status_display}</Pill> },
              ]} />
          )}
        </Panel>
        {creating && <SidePanel><NewSalesOrder onClose={() => setCreating(false)} onCreated={(so) => navigate(`/sales-orders/${so.id}`)} /></SidePanel>}
      </div>
    </>
  );
}

function NewSalesOrder({ onClose, onCreated }) {
  const data = useApi(async () => {
    const [customers, products, stock] = await Promise.all([
      apiAll("customers/", { is_active: true }), apiAll("products/", { is_active: true }),
      api("inventory/stock/", { params: { group_by: "product" } }),
    ]);
    return { customers, products, stock: Object.fromEntries(stock.map((s) => [s.product, s.quantity])) };
  });
  const in3days = new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10);
  const [form, setForm] = useState({ customer: "", priority: "NORMAL", promised_date: in3days, notes: "" });
  const [lines, setLines] = useState([{ product: "", quantity: "" }]);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const options = useMemo(() => (data.data?.products || []).map((p) => ({
    id: p.id, label: `${p.sku} · ${p.name}`, hint: `${fmt(data.data.stock[p.id] || 0)} on hand`,
  })), [data.data]);

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const so = await api("outbound/sales-orders/", { method: "POST", body: {
        ...form, customer: Number(form.customer),
        lines: lines.map((l) => ({ product: Number(l.product), quantity: Number(l.quantity) })),
      } });
      onCreated(so);
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  }

  if (data.loading) return <Panel title="New sales order"><Loading /></Panel>;
  return (
    <Panel title="New sales order">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Customer">
          <select className={inputClass} value={form.customer} required onChange={(e) => setForm({ ...form, customer: e.target.value })}>
            <option value="">Select a customer…</option>
            {data.data.customers.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
          </select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Priority">
            <Segmented value={form.priority} onChange={(v) => setForm({ ...form, priority: v })}
                       options={[["HIGH", "High"], ["NORMAL", "Normal"], ["LOW", "Low"]]} />
          </Field>
          <Field label="Promised delivery">
            <input className={inputClass} type="date" required value={form.promised_date}
                   onChange={(e) => setForm({ ...form, promised_date: e.target.value })} />
          </Field>
        </div>
        <LinesEditor lines={lines} onChange={setLines} options={options} />
        <Field label="Notes"><textarea className={inputClass} rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
        <ErrorNote error={error} />
        <div className="flex gap-2">
          <Button disabled={saving}>{saving ? "Saving…" : "Save order"}</Button>
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Panel>
  );
}

export function SalesOrderDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const so = useApi(() => api(`outbound/sales-orders/${id}/`), [id]);
  const pickList = useApi(() => (so.data?.pick_list ? api(`outbound/pick-lists/${so.data.pick_list.id}/`) : Promise.resolve(null)),
                          [so.data?.pick_list?.id]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function act(action, body) {
    if (action === "cancel" && !window.confirm("Cancel this sales order? Reserved stock is released.")) return;
    setBusy(true);
    setError(null);
    try {
      await api(`outbound/sales-orders/${id}/${action}/`, { method: "POST", body });
      so.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (so.loading && !so.data) return <Loading />;
  if (so.error) return <ErrorNote error={so.error} />;
  const o = so.data;
  const manager = can("MANAGER");
  const open = !["DELIVERED", "CANCELLED"].includes(o.status);

  return (
    <>
      <Link to="/sales-orders" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Sales orders
      </Link>
      <PageHeader code={`${o.customer_code} · promised ${o.promised_date}`} title={`${o.number} · ${o.customer_name}`}
        actions={<>
          <Pill tone={SO_TONE[o.status]} className="px-3.5 py-1.5 text-sm">{o.status_display}</Pill>
          {manager && o.status === "DRAFT" && <Button variant="accent" disabled={busy} onClick={() => act("allocate")}><Boxes className="size-4" />Allocate and create pick list</Button>}
          {manager && ["DRAFT", "ALLOCATED"].includes(o.status) && <Button variant="ghost" disabled={busy} onClick={() => act("cancel")}><X className="size-4" />Cancel</Button>}
        </>} />
      <ErrorNote error={error} />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-5">
          <Panel title="Lines">
            <Table rows={o.lines} columns={[
              { key: "product_sku", label: "Product", render: (l) => <div className="pl-1.5"><div className="font-mono font-semibold">{l.product_sku}</div><div className="text-xs text-muted">{l.product_name}</div></div> },
              { key: "quantity", label: "Quantity", align: "right", render: (l) => fmt(l.quantity) },
            ]} />
          </Panel>
          {pickList.data && (
            <Panel code={pickList.data.method} title={`Pick list ${pickList.data.number}`}
                   actions={<Pill tone={pickList.data.status === "COMPLETED" ? "low" : "accent"}>{pickList.data.lines_picked}/{pickList.data.lines_total} picked</Pill>}>
              <Table rows={pickList.data.lines} columns={[
                { key: "location_code", label: "Bin", className: "font-mono font-semibold" },
                { key: "product_sku", label: "Product", className: "font-mono" },
                { key: "lot_number", label: "Lot", render: (l) => l.lot_number ? <Link to={`/trace/${l.lot_number}`} className="font-mono text-accent hover:underline">{l.lot_number}</Link> : "—" },
                { key: "expiry_date", label: "Expiry", className: "font-mono text-xs", render: (l) => l.expiry_date || "—" },
                { key: "quantity", label: "Qty", align: "right" },
                { key: "picked_at", label: "Picked", render: (l) => l.picked_at ? <Pill tone="low">{l.picked_by_username}</Pill> : <Pill>waiting</Pill> },
              ]} />
            </Panel>
          )}
        </div>
        <Panel title="Order">
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-muted">Created</dt><dd className="text-right">{new Date(o.created_at).toLocaleDateString()} · {o.created_by_username}</dd>
            <dt className="text-muted">Promised</dt><dd className={cx("text-right font-mono", isLate(o) && "font-semibold text-high")}>{o.promised_date}</dd>
            <dt className="text-muted">Packed</dt><dd className="text-right">{o.packed_at ? `${fmt(o.packages)} pkg${o.package_weight_kg ? ` · ${fmt(o.package_weight_kg, 1)} kg` : ""} · ${o.packed_by_username}` : "—"}</dd>
            <dt className="text-muted">Shipment</dt><dd className="text-right font-mono">{o.shipment ? `${o.shipment.number} · ${o.shipment.status.toLowerCase()}` : "—"}</dd>
          </dl>
          {manager && open && (
            <div className="mt-5">
              <div className="mb-1.5 text-[13px] font-semibold text-ink/80">Priority</div>
              <Segmented value={o.priority} onChange={(v) => act("set-priority", { priority: v })}
                         options={[["HIGH", "High"], ["NORMAL", "Normal"], ["LOW", "Low"]]} />
            </div>
          )}
          {o.notes && <p className="mt-4 rounded-xl bg-field p-3 text-sm">{o.notes}</p>}
        </Panel>
      </div>
    </>
  );
}
