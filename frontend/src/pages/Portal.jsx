import { ArrowLeft, Check, CheckCircle2, Plus, Send, Truck, X } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { money } from "../components/LinesEditor";
import {
  Button, Empty, ErrorNote, Field, Loading, PageHeader, Panel, Pill, Segmented, Stat, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

export const SUPPLIER_TONE = { NOT_SENT: "muted", PENDING: "medium", ACCEPTED: "low", REJECTED: "high" };
export const NOTICE_TONE = { PREPARING: "muted", DISPATCHED: "accent", IN_TRANSIT: "accent", DELIVERED: "medium", RECEIVED: "low" };
const NOTICE_FLOW = [["PREPARING", "Preparing"], ["DISPATCHED", "Dispatched"], ["IN_TRANSIT", "In transit"], ["DELIVERED", "Delivered"]];
const today = () => new Date().toISOString().slice(0, 10);
const pct = (v) => (v == null ? "—" : `${fmt(v * 100)}%`);

/** /portal/orders: the supplier's purchase orders. */
export default function PortalOrders() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [tab, setTab] = useState("PENDING");
  const list = useApi(() => api("portal/purchase-orders/", { params: tab ? { supplier_status: tab } : {} }), [tab]);

  return (
    <>
      <PageHeader code={user?.supplier_name || "Supplier portal"} title="Purchase orders"
        subtitle="Orders from us to your company. Accept or reject each new order, then tell us when and what you are delivering." />
      <Panel title="Orders" actions={<Segmented value={tab} onChange={setTab}
        options={[["PENDING", "To respond"], ["ACCEPTED", "Accepted"], ["REJECTED", "Rejected"], ["", "All"]]} />}>
        <ErrorNote error={list.error} />
        {list.loading ? <Loading /> : (
          <Table rows={list.data?.results} onRowClick={(po) => navigate(`/portal/orders/${po.id}`)}
            empty={tab === "PENDING" ? "No orders waiting for your response." : "No orders here."}
            columns={[
              { key: "number", label: "Order", render: (po) => <span className="pl-1.5 font-mono font-semibold">{po.number}</span> },
              { key: "items", label: "Products", className: "text-sm", render: (po) => po.lines.map((l) => `${l.product_sku} × ${fmt(l.quantity_ordered)}`).join(", ") },
              { key: "order_date", label: "Ordered", className: "font-mono text-xs" },
              { key: "expected_date", label: "Delivery by", className: "font-mono text-xs", render: (po) => po.expected_date || "—" },
              { key: "total_value", label: "Value", align: "right", render: (po) => money(po.total_value) },
              { key: "supplier_status", label: "Your response", render: (po) => <Pill tone={SUPPLIER_TONE[po.supplier_status]}>{po.supplier_status_display}</Pill> },
              { key: "status", label: "Order", render: (po) => <Pill tone={po.status === "RECEIVED" ? "low" : "muted"}>{po.status_display}</Pill> },
            ]} />
        )}
      </Panel>
    </>
  );
}

/** /portal/orders/:id: respond, announce deliveries, see what the warehouse received. */
export function PortalOrderDetail() {
  const { id } = useParams();
  const order = useApi(() => api(`portal/purchase-orders/${id}/`), [id]);
  if (order.loading && !order.data) return <Loading />;
  if (order.error) return <ErrorNote error={order.error} />;
  const po = order.data;
  const open = ["APPROVED", "PARTIAL"].includes(po.status);
  const toNotify = po.lines.reduce((s, l) => s + l.quantity_to_notify, 0);

  return (
    <>
      <Link to="/portal/orders" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Purchase orders
      </Link>
      <PageHeader code={po.supplier_name} title={`Purchase order ${po.number}`}
        actions={<Pill tone={SUPPLIER_TONE[po.supplier_status]} className="px-3.5 py-1.5 text-sm">{po.supplier_status_display}</Pill>} />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          {po.supplier_status === "PENDING" && <RespondForm po={po} onDone={order.reload} />}
          {po.supplier_status !== "PENDING" && (
            <Panel title="Order lines">
              <Table rows={po.lines} columns={[
                { key: "product_sku", label: "Product", render: (l) => <div className="pl-1.5"><div className="font-mono font-semibold">{l.product_sku}</div><div className="text-xs text-muted">{l.product_name}</div></div> },
                { key: "quantity_ordered", label: "Ordered", align: "right", render: (l) => fmt(l.quantity_ordered) },
                { key: "quantity_confirmed", label: "You confirmed", align: "right", render: (l) => l.quantity_confirmed == null ? "—" : fmt(l.quantity_confirmed) },
                { key: "quantity_received", label: "Received by us", align: "right", render: (l) => fmt(l.quantity_received) },
                { key: "quantity_outstanding", label: "Still to deliver", align: "right", render: (l) => fmt(l.quantity_outstanding) },
                { key: "unit_price", label: "Unit price", align: "right", render: (l) => money(l.unit_price) },
              ]} />
            </Panel>
          )}
          {po.supplier_status === "ACCEPTED" && open && toNotify > 0 && <NoticeForm po={po} onDone={order.reload} />}
          {po.shipment_notices.length > 0 && (
            <Panel title="Your delivery notices">
              <div className="space-y-3">{po.shipment_notices.map((n) => <NoticeCard key={n.id} notice={n} onChange={order.reload} />)}</div>
            </Panel>
          )}
          {po.receipts.length > 0 && (
            <Panel title="What our warehouse received">
              <Table rows={po.receipts} columns={[
                { key: "number", label: "Receipt", render: (r) => <span className="pl-1.5 font-mono font-semibold">{r.number}</span> },
                { key: "arrival_date", label: "Arrived", className: "font-mono text-xs" },
                { key: "notice", label: "Your notice", className: "font-mono text-xs", render: (r) => r.shipment_notice_number || "—" },
                { key: "received", label: "Counted", align: "right", render: (r) => r.summary.received == null ? "inspecting…" : fmt(r.summary.received) },
                { key: "rejected", label: "Rejected", align: "right", render: (r) => fmt(r.summary.rejected) },
                { key: "missing", label: "Missing", align: "right", render: (r) => fmt(r.summary.missing) },
                { key: "delay", label: "On time?", render: (r) => r.summary.delay_days == null ? "—"
                  : r.summary.delay_days > 0 ? <Pill tone="high">{r.summary.delay_days} d late</Pill> : <Pill tone="low">on time</Pill> },
              ]} />
            </Panel>
          )}
        </div>

        <Panel title="Order details">
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-muted">Order date</dt><dd className="text-right font-mono">{po.order_date}</dd>
            <dt className="text-muted">Delivery by</dt><dd className="text-right font-mono">{po.expected_date || "—"}</dd>
            {po.proposed_delivery_date && <><dt className="text-muted">You proposed</dt><dd className="text-right font-mono text-medium">{po.proposed_delivery_date} (awaiting our decision)</dd></>}
            <dt className="text-muted">Deliver to</dt><dd className="text-right">{po.deliver_to}</dd>
            <dt className="text-muted">Value</dt><dd className="text-right font-mono font-semibold">{money(po.total_value)}</dd>
            <dt className="text-muted">Order status</dt><dd className="text-right">{po.status_display}</dd>
            {po.supplier_responded_at && <><dt className="text-muted">You responded</dt><dd className="text-right">{new Date(po.supplier_responded_at).toLocaleString()}</dd></>}
          </dl>
          {po.supplier_note && <p className="mt-4 rounded-xl bg-field p-3 text-sm">{po.supplier_note}</p>}
        </Panel>
      </div>
    </>
  );
}

function RespondForm({ po, onDone }) {
  const [qty, setQty] = useState(() => Object.fromEntries(po.lines.map((l) => [l.id, l.quantity_ordered])));
  const [proposed, setProposed] = useState("");
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function send(accept) {
    setBusy(true); setError(null);
    try {
      await api(`portal/purchase-orders/${po.id}/respond/`, { method: "POST", body: accept
        ? { accept: true, note, quantities: Object.fromEntries(Object.entries(qty).map(([k, v]) => [k, Number(v)])), proposed_delivery_date: proposed || null }
        : { accept: false, note } });
      onDone();
    } catch (e) { setError(e); setBusy(false); }
  }

  return (
    <Panel code="ACTION" title="Respond to this order">
      <div className="space-y-4">
        <p className="text-sm text-muted">Confirm the quantity you can deliver for each product (lower it if you cannot supply everything), and propose another date if you cannot deliver by {po.expected_date}.</p>
        <div className="space-y-2">
          {po.lines.map((l) => (
            <div key={l.id} className="grid items-center gap-3 rounded-2xl bg-field p-3 ring-1 ring-line sm:grid-cols-[1fr_140px]">
              <div><span className="font-mono font-semibold">{l.product_sku}</span> <span className="text-sm text-muted">{l.product_name}</span>
                <div className="text-xs text-muted">ordered {fmt(l.quantity_ordered)} × {money(l.unit_price)}</div></div>
              <Field label="You can deliver">
                <input className={cx(inputClass, "bg-panel font-mono")} type="number" min="0" max={l.quantity_ordered}
                       value={qty[l.id]} onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })} disabled={rejecting} />
              </Field>
            </div>
          ))}
        </div>
        {!rejecting && (
          <Field label="Different delivery date (optional)" hint={`Requested: ${po.expected_date}`}>
            <input className={inputClass} type="date" min={today()} value={proposed} onChange={(e) => setProposed(e.target.value)} />
          </Field>
        )}
        <Field label={rejecting ? "Reason for rejecting" : "Comment (optional)"}>
          <textarea className={inputClass} rows={2} value={note} onChange={(e) => setNote(e.target.value)} required={rejecting}
                    placeholder={rejecting ? "e.g. Product discontinued, cannot meet the price" : ""} />
        </Field>
        <ErrorNote error={error} />
        {rejecting ? (
          <div className="flex gap-2">
            <Button disabled={busy || !note.trim()} onClick={() => send(false)}><X className="size-4" />Reject order</Button>
            <Button variant="ghost" onClick={() => setRejecting(false)}>Back</Button>
          </div>
        ) : (
          <div className="flex gap-2">
            <Button variant="accent" disabled={busy} onClick={() => send(true)}><Check className="size-4" />Accept order</Button>
            <Button variant="ghost" onClick={() => setRejecting(true)}><X className="size-4" />Reject…</Button>
          </div>
        )}
      </div>
    </Panel>
  );
}

function NoticeForm({ po, onDone }) {
  const lines = po.lines.filter((l) => l.quantity_to_notify > 0);
  const [form, setForm] = useState({ dispatch_date: today(), expected_arrival_date: po.expected_date || today(), tracking_reference: "", carrier: "", notes: "" });
  const [qty, setQty] = useState(() => Object.fromEntries(lines.map((l) => [l.id, l.quantity_to_notify])));
  const [open, setOpen] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await api(`portal/purchase-orders/${po.id}/notices/`, { method: "POST", body: {
        ...form, quantities: Object.fromEntries(Object.entries(qty).map(([k, v]) => [k, Number(v || 0)])) } });
      setOpen(false); onDone();
    } catch (err) { setError(err); } finally { setBusy(false); }
  }

  if (!open) {
    return (
      <div className="rise flex flex-wrap items-center gap-4 rounded-3xl bg-accent-soft/60 p-5 ring-1 ring-accent/30">
        <Truck className="size-7 text-accent" />
        <div className="flex-1 text-sm">Ready to ship? Send a delivery notice so our warehouse knows what is coming and when.</div>
        <Button variant="accent" onClick={() => setOpen(true)}><Plus className="size-4" />New delivery notice</Button>
      </div>
    );
  }
  return (
    <Panel code="ASN" title="New delivery notice">
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Dispatch date"><input className={inputClass} type="date" required value={form.dispatch_date} onChange={set("dispatch_date")} /></Field>
          <Field label="Expected arrival at our warehouse"><input className={inputClass} type="date" required min={form.dispatch_date} value={form.expected_arrival_date} onChange={set("expected_arrival_date")} /></Field>
          <Field label="Delivery note / tracking number"><input className={cx(inputClass, "font-mono")} value={form.tracking_reference} onChange={set("tracking_reference")} /></Field>
          <Field label="Carrier"><input className={inputClass} value={form.carrier} onChange={set("carrier")} /></Field>
        </div>
        <div className="space-y-2">
          <div className="text-[13px] font-semibold text-ink/80">Quantity in this delivery</div>
          {lines.map((l) => (
            <div key={l.id} className="grid items-center gap-3 rounded-2xl bg-field p-3 ring-1 ring-line sm:grid-cols-[1fr_140px]">
              <div><span className="font-mono font-semibold">{l.product_sku}</span>
                <div className="text-xs text-muted">{fmt(l.quantity_to_notify)} still to deliver</div></div>
              <input className={cx(inputClass, "bg-panel font-mono")} type="number" min="0" max={l.quantity_to_notify}
                     value={qty[l.id]} onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })} />
            </div>
          ))}
        </div>
        <Field label="Notes"><textarea className={inputClass} rows={2} value={form.notes} onChange={set("notes")} /></Field>
        <ErrorNote error={error} />
        <div className="flex gap-2">
          <Button variant="accent" disabled={busy}><Send className="size-4" />{busy ? "Sending…" : "Send delivery notice"}</Button>
          <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
        </div>
      </form>
    </Panel>
  );
}

function NoticeCard({ notice: n, onChange }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [tracking, setTracking] = useState(n.tracking_reference);
  const done = n.status === "RECEIVED";
  const position = NOTICE_FLOW.findIndex(([v]) => v === n.status);

  async function update(body) {
    setBusy(true); setError(null);
    try { await api(`portal/notices/${n.id}/update/`, { method: "POST", body }); onChange(); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }

  return (
    <div className="rounded-2xl p-4 ring-1 ring-line">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="font-mono font-semibold">{n.number}</span>
        <Pill tone={NOTICE_TONE[n.status]}>{n.status_display}</Pill>
        <span className="text-xs text-muted">dispatch {n.dispatch_date} · arrival {n.expected_arrival_date}{n.carrier && ` · ${n.carrier}`}</span>
      </div>
      <div className="mb-3 flex flex-wrap gap-1.5">{n.lines.map((l) => <Pill key={l.po_line} tone="accent">{l.product_sku} × {fmt(l.quantity)}</Pill>)}</div>
      {done ? (
        <div className="flex items-center gap-2 text-sm text-low"><CheckCircle2 className="size-4" />Received by our warehouse{n.tracking_reference && ` · ${n.tracking_reference}`}.</div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {NOTICE_FLOW.map(([v, label], i) => (
              <button key={v} type="button" disabled={busy || i < position} onClick={() => i !== position && update({ status: v })}
                      className={cx("rounded-full px-3 py-1 text-xs font-semibold ring-1 transition-colors",
                                    i === position ? "bg-accent text-accent-ink ring-accent" : i < position ? "bg-low-soft text-low ring-low/20" : "ring-line hover:ring-accent")}>
                {label}
              </button>
            ))}
          </div>
          <div className="flex gap-2">
            <input className={cx(inputClass, "py-1.5 font-mono")} placeholder="Tracking number" value={tracking} onChange={(e) => setTracking(e.target.value)} />
            <Button variant="ghost" className="px-3 py-1.5" disabled={busy || tracking === n.tracking_reference} onClick={() => update({ tracking_reference: tracking })}>Save</Button>
          </div>
        </div>
      )}
      {error && <div className="mt-2 text-sm text-high">{error.message}</div>}
    </div>
  );
}

/** /portal/performance: the supplier's own record. */
export function PortalPerformance() {
  const { user } = useAuth();
  const perf = useApi(() => api("portal/performance/"));
  const p = perf.data || {};
  return (
    <>
      <PageHeader code={user?.supplier_name || "Supplier portal"} title="My performance"
        subtitle="How you respond to our orders and how your deliveries arrive. We use this record, including your actual lead times, to plan orders and improve our delivery predictions." />
      <ErrorNote error={perf.error} />
      {perf.loading ? <Loading /> : (
        <>
          <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Orders received" value={fmt(p.orders_sent || 0)} />
            <Stat label="Accepted" value={pct(p.acceptance_rate)} tone="accent" meter={p.acceptance_rate ?? undefined} />
            <Stat label="Deliveries on time" value={pct(p.on_time_rate)} tone={p.on_time_rate < 0.8 ? "high" : "default"} meter={p.on_time_rate ?? undefined} />
            <Stat label="Fill rate" value={pct(p.fill_rate)} tone={p.fill_rate < 0.95 ? "medium" : "default"} meter={p.fill_rate ?? undefined} note="units delivered ÷ expected" />
          </div>
          <Panel title="Details">
            {!p.orders_sent ? <Empty>No orders yet.</Empty> : (
              <dl className="grid max-w-xl grid-cols-2 gap-y-2 text-sm">
                <dt className="text-muted">Average response time</dt><dd className="text-right font-mono">{p.avg_response_hours == null ? "—" : `${fmt(p.avg_response_hours, 1)} h`}</dd>
                <dt className="text-muted">Orders rejected</dt><dd className="text-right font-mono">{fmt(p.rejected || 0)}</dd>
                <dt className="text-muted">Delivery dates changed</dt><dd className="text-right font-mono">{fmt(p.date_changes || 0)}</dd>
                <dt className="text-muted">Deliveries received</dt><dd className="text-right font-mono">{fmt(p.deliveries || 0)}</dd>
                <dt className="text-muted">With a delivery notice</dt><dd className="text-right font-mono">{fmt(p.with_delivery_notice || 0)}</dd>
                <dt className="text-muted">Average delay</dt><dd className="text-right font-mono">{p.avg_delay_days == null ? "—" : `${p.avg_delay_days} days`}</dd>
                <dt className="text-muted">Average lead time</dt><dd className="text-right font-mono">{p.avg_lead_time_days == null ? "—" : `${p.avg_lead_time_days} days`}</dd>
                <dt className="text-muted">Units rejected at inspection</dt><dd className="text-right font-mono">{pct(p.rejection_rate)}</dd>
              </dl>
            )}
          </Panel>
        </>
      )}
    </>
  );
}
