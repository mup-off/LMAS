import {
  AlertTriangle, ArrowLeft, Ban, CalendarClock, Check, ClipboardCheck, PackageCheck, Plus, Printer, Truck, X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiAll } from "../api";
import { useAuth } from "../auth";
import LinesEditor, { money } from "../components/LinesEditor";
import {
  Button, ErrorNote, SidePanel, Field, Loading, PageHeader, Panel, Pill, Segmented, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";
import { NOTICE_TONE, SUPPLIER_TONE } from "./Portal";

export const PO_TONE = { DRAFT: "muted", APPROVED: "accent", PARTIAL: "medium", RECEIVED: "low", CLOSED: "dark", CANCELLED: "high" };
const REJECT_REASONS = [["DAMAGED", "Damaged"], ["WRONG_ITEM", "Wrong item"], ["EXPIRED", "Expired / short shelf life"],
                        ["QUALITY", "Failed quality check"], ["OTHER", "Other"]];
const today = () => new Date().toISOString().slice(0, 10);
const plural = (n, word) => `${fmt(n)} ${word}${Math.abs(n) === 1 ? "" : "s"}`;

/** "2 days late" / "on time" / "3 days early" */
function DelayPill({ days }) {
  if (days == null) return null;
  if (days > 0) return <Pill tone="high"><CalendarClock className="size-3" />{plural(days, "day")} late</Pill>;
  if (days < 0) return <Pill tone="low">{plural(-days, "day")} early</Pill>;
  return <Pill tone="low">on time</Pill>;
}

export default function PurchaseOrders() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const isBuyer = can("PROCUREMENT");          // creates and manages purchase orders
  const seesAll = can("MANAGER", "PROCUREMENT"); // Warehouse Staff only see orders on their way
  const [tab, setTab] = useState(seesAll ? "" : "APPROVED");
  const [creating, setCreating] = useState(false);
  const list = useApi(() => api("inbound/purchase-orders/", {
    params: tab === "inspect" ? { awaiting_inspection: "true" } : { status: tab },
  }), [tab]);

  return (
    <>
      <PageHeader code="Inbound" title="Purchase orders"
        subtitle={seesAll
          ? "Order from suppliers, follow deliveries, and see what arrived late, short or damaged."
          : "Orders on their way. Record each delivery when it arrives, then inspect it to put the accepted goods into stock."}
        actions={isBuyer && <Button variant="accent" onClick={() => setCreating(true)}><Plus className="size-4" />New purchase order</Button>} />

      <div className={cx("grid gap-5", creating && "2xl:grid-cols-[minmax(0,1fr)_520px]")}>
        <Panel title="Orders" actions={
          <Segmented value={tab} onChange={setTab} options={[
            ...(seesAll ? [["", "All"], ["DRAFT", "Draft"]] : []),
            ["APPROVED", "On order"], ["inspect", "To inspect"], ["PARTIAL", "Partial"], ["RECEIVED", "Received"],
            ...(seesAll ? [["CLOSED", "Closed short"]] : []),
          ]} />}>
          <ErrorNote error={list.error} />
          {list.loading ? <Loading /> : (
            <Table rows={list.data?.results} onRowClick={(po) => navigate(`/purchase-orders/${po.id}`)}
              empty="No purchase orders here."
              columns={[
                { key: "number", label: "PO", render: (po) => <span className="pl-1.5 font-mono font-semibold">{po.number}</span> },
                { key: "supplier", label: "Supplier", render: (po) => (
                  <div><div className="font-medium">{po.supplier_name}</div><div className="text-xs text-muted">{po.supplier_code}</div></div>
                ) },
                { key: "items", label: "Items", className: "text-sm", render: (po) => po.lines.map((l) => l.product_sku).join(", ") },
                { key: "progress", label: "Accepted", render: (po) => <ReceivedBar lines={po.lines} /> },
                { key: "expected_date", label: "Expected", render: (po) => (
                  <span className={cx("font-mono text-xs", isOverdue(po) && "font-semibold text-high")}>
                    {po.expected_date || "—"}{isOverdue(po) && " · overdue"}
                  </span>
                ) },
                { key: "total_value", label: "Value", align: "right", render: (po) => money(po.total_value) },
                { key: "supplier_status", label: "Supplier", render: (po) => po.supplier_status === "NOT_SENT" ? <span className="text-muted">—</span>
                  : <Pill tone={SUPPLIER_TONE[po.supplier_status]}>{po.supplier_status === "PENDING" ? "awaiting reply" : po.supplier_status.toLowerCase()}{po.proposed_delivery_date && " · new date?"}</Pill> },
                { key: "status", label: "Status", render: (po) => po.awaiting_inspection
                  ? <Pill tone="medium"><ClipboardCheck className="size-3" />arrived · inspect</Pill>
                  : <Pill tone={PO_TONE[po.status]}>{po.status_display}</Pill> },
              ]} />
          )}
        </Panel>
        {creating && <SidePanel><NewPurchaseOrder onClose={() => setCreating(false)}
                                       onCreated={(po) => navigate(`/purchase-orders/${po.id}`)} /></SidePanel>}
      </div>
    </>
  );
}

function isOverdue(po) {
  return ["APPROVED", "PARTIAL"].includes(po.status) && !po.awaiting_inspection && po.expected_date && po.expected_date < today();
}

function ReceivedBar({ lines }) {
  const ordered = lines.reduce((s, l) => s + l.quantity_ordered, 0);
  const received = lines.reduce((s, l) => s + l.quantity_received, 0);
  return (
    <div className="flex items-center gap-2">
      <span className="h-1.5 w-20 overflow-hidden rounded-full bg-line">
        <span className="block h-full rounded-full bg-low" style={{ width: `${ordered ? (received / ordered) * 100 : 0}%` }} />
      </span>
      <span className="font-mono text-xs text-muted">{fmt(received)}/{fmt(ordered)}</span>
    </div>
  );
}

function NewPurchaseOrder({ onClose, onCreated }) {
  const suppliers = useApi(() => apiAll("suppliers/", { is_active: true }));
  const [supplier, setSupplier] = useState("");
  const [offers, setOffers] = useState([]);
  const [lines, setLines] = useState([{ product: "", quantity_ordered: "" }]);
  const [expected, setExpected] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setOffers([]);
    if (supplier) apiAll("supplier-products/", { supplier }).then(setOffers).catch(() => {});
  }, [supplier]);

  const options = useMemo(() => offers.map((o) => ({
    id: o.product, label: o.product_sku, min: o.min_order_qty, price: o.unit_price, lead: o.promised_lead_time_days,
    hint: `${money(o.unit_price)} each · min. order ${fmt(o.min_order_qty)} · promised ${o.promised_lead_time_days} days`,
  })), [offers]);
  const chosen = lines.map((l) => options.find((o) => String(o.id) === String(l.product))).filter(Boolean);
  const total = lines.reduce((s, l) => {
    const o = options.find((x) => String(x.id) === String(l.product));
    return s + (o ? Number(o.price) * Number(l.quantity_ordered || 0) : 0);
  }, 0);
  const promised = chosen.length ? Math.max(...chosen.map((o) => o.lead)) : null;

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const po = await api("inbound/purchase-orders/", { method: "POST", body: {
        supplier: Number(supplier), notes, expected_date: expected || null,
        lines: lines.map((l) => ({ product: Number(l.product), quantity_ordered: Number(l.quantity_ordered) })),
      } });
      onCreated(po);
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  }

  return (
    <Panel title="New purchase order">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Supplier">
          <select className={inputClass} value={supplier} required
                  onChange={(e) => { setSupplier(e.target.value); setLines([{ product: "", quantity_ordered: "" }]); }}>
            <option value="">Select a supplier…</option>
            {(suppliers.data || []).map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}
          </select>
        </Field>
        {supplier && (offers.length
          ? <LinesEditor lines={lines} onChange={setLines} options={options} qtyKey="quantity_ordered" qtyLabel="Quantity" />
          : <div className="text-sm text-muted">This supplier has no products set up.</div>)}
        <Field label="Expected delivery"
               hint={promised != null ? `Leave empty to use the promised lead time (${promised} days after approval).` : "Leave empty to use the supplier's promised lead time."}>
          <input className={inputClass} type="date" min={today()} value={expected} onChange={(e) => setExpected(e.target.value)} />
        </Field>
        <Field label="Notes"><textarea className={inputClass} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
        <div className="flex items-center justify-between rounded-2xl bg-field px-4 py-3">
          <span className="text-sm text-muted">Order value</span>
          <span className="font-display text-2xl font-bold">{money(total)}</span>
        </div>
        <ErrorNote error={error} />
        <div className="flex gap-2">
          <Button disabled={saving || !supplier}>{saving ? "Saving…" : "Save as draft"}</Button>
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Panel>
  );
}

export function PurchaseOrderDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const po = useApi(() => api(`inbound/purchase-orders/${id}/`), [id]);
  const receipts = useApi(() => api("inbound/receipts/", { params: { purchase_order: id } }), [id]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [justAccepted, setJustAccepted] = useState(null);
  const reload = () => { po.reload(); receipts.reload(); };

  async function act(action, body) {
    setBusy(true);
    setError(null);
    try {
      await api(`inbound/purchase-orders/${id}/${action}/`, { method: "POST", body });
      reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (po.loading && !po.data) return <Loading />;
  if (po.error) return <ErrorNote error={po.error} />;
  const p = po.data;
  const allReceipts = receipts.data?.results || [];
  const arrived = allReceipts.find((r) => r.status === "ARRIVED");
  const open = ["APPROVED", "PARTIAL"].includes(p.status);
  const outstanding = p.lines.reduce((s, l) => s + l.quantity_outstanding, 0);
  const buyer = can("PROCUREMENT");
  const keeper = can("STOREKEEPER");

  return (
    <>
      <Link to="/purchase-orders" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Purchase orders
      </Link>
      <PageHeader code={`${p.supplier_code} · ${p.warehouse_code}`} title={`${p.number} · ${p.supplier_name}`}
        actions={<>
          <Pill tone={PO_TONE[p.status]} className="px-3.5 py-1.5 text-sm">{p.status_display}</Pill>
          {buyer && p.status === "DRAFT" && <Button variant="accent" disabled={busy} onClick={() => act("approve")}><Check className="size-4" />Approve and send</Button>}
          {buyer && (p.status === "DRAFT" || (p.status === "APPROVED" && !allReceipts.length)) && (
            <Button variant="ghost" disabled={busy} onClick={() => window.confirm("Cancel this purchase order?") && act("cancel")}><X className="size-4" />Cancel</Button>
          )}
          {buyer && open && allReceipts.length > 0 && !arrived && (
            <Button variant="ghost" disabled={busy} onClick={() => {
              const reason = window.prompt(`Close ${p.number} short? The ${fmt(outstanding)} outstanding units will no longer be expected.\nReason:`);
              if (reason !== null) act("close-short", { reason });
            }}><Ban className="size-4" />Close short</Button>
          )}
        </>} />
      <ErrorNote error={error} />
      <Steps po={p} receipts={allReceipts} />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          <SupplierResponse po={p} canDecide={buyer} onChange={reload} />
          {keeper && open && !arrived && <ArrivalForm po={p} onDone={reload} />}
          {keeper && arrived && <InspectionForm receipt={arrived} onDone={(r) => { setJustAccepted(r); reload(); }} />}
          {!keeper && arrived && (
            <div className="rounded-3xl bg-medium-soft p-4 text-sm font-medium text-medium ring-1 ring-medium/20">
              {arrived.number} arrived on {arrived.arrival_date} and is waiting for the warehouse to inspect it.
            </div>
          )}
          {justAccepted && <AcceptedBanner receipt={justAccepted} />}

          <Panel title="Ordered vs accepted">
            <Table rows={p.lines} columns={[
              { key: "product_sku", label: "Product", render: (l) => <div className="pl-1.5"><div className="font-mono font-semibold">{l.product_sku}</div><div className="text-xs text-muted">{l.product_name}</div></div> },
              { key: "quantity_ordered", label: "Ordered", align: "right", render: (l) => fmt(l.quantity_ordered) },
              { key: "quantity_confirmed", label: "Confirmed", align: "right", render: (l) => l.quantity_confirmed == null ? "—"
                : <span className={cx(l.quantity_confirmed < l.quantity_ordered && "font-semibold text-medium")}>{fmt(l.quantity_confirmed)}</span> },
              { key: "quantity_received", label: "Accepted", align: "right", render: (l) => fmt(l.quantity_received) },
              { key: "quantity_outstanding", label: "Outstanding", align: "right", render: (l) =>
                l.quantity_outstanding ? <span className="font-semibold text-medium">{fmt(l.quantity_outstanding)}</span> : "0" },
              { key: "unit_price", label: "Unit price", align: "right", render: (l) => money(l.unit_price) },
              { key: "value", label: "Value", align: "right", render: (l) => money(l.unit_price * l.quantity_ordered) },
            ]} />
            {p.status === "CLOSED" && (
              <p className="mt-3 text-sm text-muted">Closed short by {p.closed_by_username} on {new Date(p.closed_at).toLocaleDateString()}{p.close_reason && `: ${p.close_reason}`}.</p>
            )}
          </Panel>

          <Panel title="Deliveries">
            {receipts.loading ? <Loading /> : allReceipts.length
              ? <div className="space-y-3">{allReceipts.map((r) => <ReceiptCard key={r.id} receipt={r} />)}</div>
              : <div className="py-6 text-center text-sm text-muted">No delivery recorded yet.</div>}
          </Panel>
        </div>

        <div className="space-y-5">
          <Panel title="Details">
            <dl className="grid grid-cols-2 gap-y-2 text-sm">
              <dt className="text-muted">Created</dt><dd className="text-right">{new Date(p.created_at).toLocaleDateString()} · {p.created_by_username}</dd>
              <dt className="text-muted">Approved</dt><dd className="text-right">{p.approved_at ? `${new Date(p.approved_at).toLocaleDateString()} · ${p.approved_by_username}` : "—"}</dd>
              <dt className="text-muted">Order date</dt><dd className="text-right font-mono">{p.order_date || "—"}</dd>
              <dt className="text-muted">Expected delivery</dt><dd className="text-right font-mono">{p.expected_date || "on approval"}</dd>
              <dt className="text-muted">Promised lead time</dt><dd className="text-right">{p.promised_lead_time_days != null ? `${p.promised_lead_time_days} days` : "—"}</dd>
              <dt className="text-muted">Value</dt><dd className="text-right font-mono font-semibold">{money(p.total_value)}</dd>
            </dl>
            {p.notes && <p className="mt-4 rounded-xl bg-field p-3 text-sm">{p.notes}</p>}
          </Panel>
          {can("MANAGER", "PROCUREMENT") && <SupplierPerformance supplier={p.supplier} name={p.supplier_name} />}
        </div>
      </div>
    </>
  );
}

/** Ordered → Arrived → Inspected → In stock */
function Steps({ po, receipts }) {
  const arrived = receipts.some((r) => r.status === "ARRIVED");
  const accepted = receipts.some((r) => r.status === "ACCEPTED");
  const steps = [
    ["Ordered", po.status !== "DRAFT" && po.status !== "CANCELLED", po.order_date],
    ["Arrived", arrived || accepted, receipts[0]?.arrival_date],
    ["Inspected", accepted && !arrived, null],
    ["In stock", ["RECEIVED", "PARTIAL", "CLOSED"].includes(po.status), po.status === "PARTIAL" ? "partly" : null],
  ];
  return (
    <div className="rise mb-5 grid grid-cols-4 gap-2">
      {steps.map(([label, done, note], i) => (
        <div key={label} className={cx("flex items-center gap-2 rounded-2xl px-3 py-2.5 text-sm ring-1",
                                       done ? "bg-low-soft/60 font-semibold text-low ring-low/20" : "bg-panel text-muted ring-line")}>
          <span className={cx("grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold",
                              done ? "bg-low text-white" : "bg-field ring-1 ring-line")}>{done ? <Check className="size-3.5" /> : i + 1}</span>
          <span className="truncate">{label}{note && <span className="ml-1 font-mono text-xs font-normal">{note}</span>}</span>
        </div>
      ))}
    </div>
  );
}

function ArrivalForm({ po, onDone }) {
  const notices = (po.shipment_notices || []).filter((n) => n.status !== "RECEIVED");
  const [form, setForm] = useState({ arrival_date: today(), delivery_note: "", shipment_notice: notices[0]?.id ?? "" });
  const notice = notices.find((n) => String(n.id) === String(form.shipment_notice));
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const lateBy = po.expected_date ? Math.round((new Date(form.arrival_date) - new Date(po.expected_date)) / 864e5) : null;

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await api(`inbound/purchase-orders/${po.id}/arrive/`, { method: "POST",
        body: { ...form, shipment_notice: form.shipment_notice ? Number(form.shipment_notice) : null } });
      onDone();
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  }

  return (
    <Panel code="STEP 1" title="Record the delivery's arrival">
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm text-muted">Record the delivery as soon as it reaches the dock. Stock is not updated until the goods are inspected.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Actual arrival date">
            <input className={inputClass} type="date" required max={today()} min={po.order_date || undefined}
                   value={form.arrival_date} onChange={(e) => setForm({ ...form, arrival_date: e.target.value })} />
          </Field>
          <Field label="Supplier's delivery note no." hint={notice?.tracking_reference && !form.delivery_note ? `Taken from the notice: ${notice.tracking_reference}` : null}>
            <input className={inputClass} value={form.delivery_note} onChange={(e) => setForm({ ...form, delivery_note: e.target.value })} />
          </Field>
        </div>
        {notices.length > 0 && (
          <Field label="Supplier's delivery notice" hint="Links what the supplier announced to what you count.">
            <select className={inputClass} value={form.shipment_notice} onChange={(e) => setForm({ ...form, shipment_notice: e.target.value })}>
              <option value="">No notice for this delivery</option>
              {notices.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.number} · {n.lines.map((l) => `${l.product_sku} × ${l.quantity}`).join(", ")} · arriving {n.expected_arrival_date}
                </option>
              ))}
            </select>
          </Field>
        )}
        {lateBy != null && (
          <div className="flex items-center gap-2 text-sm">Expected {po.expected_date}: <DelayPill days={lateBy} /></div>
        )}
        <ErrorNote error={error} />
        <Button variant="accent" disabled={saving}><Truck className="size-4" />{saving ? "Saving…" : "Delivery has arrived"}</Button>
      </form>
    </Panel>
  );
}

function InspectionForm({ receipt, onDone }) {
  const [rows, setRows] = useState(() => Object.fromEntries(receipt.lines.map((l) => [l.id, {
    quantity_received: l.quantity_expected, quantity_rejected: 0, reject_reason: "", lot_number: "", expiry_date: "",
  }])));
  const [notes, setNotes] = useState("");
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (id, k, v) => setRows((r) => ({ ...r, [id]: { ...r[id], [k]: v } }));
  const num = (v) => Number(v || 0);

  const totals = receipt.lines.reduce((t, l) => {
    const r = rows[l.id];
    const received = num(r.quantity_received);
    const rejected = num(r.quantity_rejected);
    return {
      expected: t.expected + l.quantity_expected, received: t.received + received,
      missing: t.missing + Math.max(l.quantity_expected - received, 0), rejected: t.rejected + rejected,
      accepted: t.accepted + Math.max(received - rejected, 0),
    };
  }, { expected: 0, received: 0, missing: 0, rejected: 0, accepted: 0 });

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const result = await api(`inbound/receipts/${receipt.id}/inspect/`, { method: "POST", body: {
        notes,
        lines: receipt.lines.map((l) => {
          const r = rows[l.id];
          return {
            line: l.id, quantity_received: num(r.quantity_received), quantity_rejected: num(r.quantity_rejected),
            reject_reason: num(r.quantity_rejected) ? r.reject_reason : "", lot_number: r.lot_number || undefined,
            expiry_date: r.expiry_date || null,
          };
        }),
      } });
      onDone(result);
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  }

  return (
    <Panel code="STEP 2" title={`Inspect ${receipt.number}`}
           actions={<span className="flex items-center gap-2 text-sm text-muted">arrived {receipt.arrival_date} <DelayPill days={receipt.summary.delay_days} /></span>}>
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm text-muted">Count each product, reject anything damaged or wrong, and give the lot details. Only accepted units go into stock; missing and rejected units stay on order.</p>
        <div className="space-y-3">
          {receipt.lines.map((l) => {
            const r = rows[l.id];
            const received = num(r.quantity_received);
            const rejected = num(r.quantity_rejected);
            const missing = Math.max(l.quantity_expected - received, 0);
            const accepted = Math.max(received - rejected, 0);
            return (
              <div key={l.id} className="space-y-3 rounded-2xl bg-field p-3 ring-1 ring-line">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <div><span className="font-mono font-semibold">{l.product_sku}</span> <span className="text-sm text-muted">{l.product_name}</span></div>
                  <div className="text-xs text-muted">expected <b className="font-mono text-ink">{fmt(l.quantity_expected)}</b>
                    {l.quantity_notified != null && <> · supplier announced <b className="font-mono text-ink">{fmt(l.quantity_notified)}</b></>}</div>
                </div>
                <div className="grid gap-3 sm:grid-cols-4">
                  <Field label="Counted">
                    <input className={cx(inputClass, "bg-panel font-mono")} type="number" min="0" required
                           value={r.quantity_received} onChange={(e) => set(l.id, "quantity_received", e.target.value)} />
                  </Field>
                  <Field label="Rejected">
                    <input className={cx(inputClass, "bg-panel font-mono")} type="number" min="0" max={received}
                           value={r.quantity_rejected} onChange={(e) => set(l.id, "quantity_rejected", e.target.value)} />
                  </Field>
                  <Field label="Supplier lot no.">
                    <input className={cx(inputClass, "bg-panel font-mono")} placeholder="auto" value={r.lot_number}
                           onChange={(e) => set(l.id, "lot_number", e.target.value)} />
                  </Field>
                  <Field label="Expiry date">
                    <input className={cx(inputClass, "bg-panel")} type="date" value={r.expiry_date}
                           onChange={(e) => set(l.id, "expiry_date", e.target.value)} />
                  </Field>
                </div>
                {rejected > 0 && (
                  <Field label="Reason for rejecting">
                    <select className={cx(inputClass, "bg-panel")} required value={r.reject_reason}
                            onChange={(e) => set(l.id, "reject_reason", e.target.value)}>
                      <option value="">Select…</option>
                      {REJECT_REASONS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
                    </select>
                  </Field>
                )}
                <div className="flex flex-wrap gap-1.5">
                  <Pill tone="low">{fmt(accepted)} accepted</Pill>
                  {missing > 0 && <Pill tone="high"><AlertTriangle className="size-3" />{fmt(missing)} missing</Pill>}
                  {rejected > 0 && <Pill tone="medium">{fmt(rejected)} rejected</Pill>}
                  {accepted > l.quantity_expected && <Pill tone="high">{fmt(accepted - l.quantity_expected)} more than expected: reject the extra</Pill>}
                </div>
              </div>
            );
          })}
        </div>
        <Comparison s={{ ...totals, delay_days: receipt.summary.delay_days, lead_time_days: receipt.summary.lead_time_days,
                         promised_lead_time_days: receipt.summary.promised_lead_time_days }} />
        <Field label="Inspection notes"><textarea className={inputClass} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
        <ErrorNote error={error} />
        <Button variant="accent" disabled={saving}><PackageCheck className="size-4" />{saving ? "Saving…" : `Accept ${fmt(totals.accepted)} units into stock`}</Button>
      </form>
    </Panel>
  );
}

/** Expected / received / missing / rejected / accepted, delay and lead time. */
function Comparison({ s }) {
  const cells = [
    ["Expected", s.expected, ""], ["Received", s.received, ""], ["Missing", s.missing, s.missing ? "text-high" : ""],
    ["Rejected", s.rejected, s.rejected ? "text-medium" : ""], ["Accepted", s.accepted, "text-low"],
  ];
  const vsPromised = s.lead_time_days != null && s.promised_lead_time_days != null ? s.lead_time_days - s.promised_lead_time_days : null;
  return (
    <div className="rounded-2xl bg-panel p-3 ring-1 ring-line">
      <div className="grid grid-cols-5 gap-2 text-center">
        {cells.map(([label, v, tone]) => (
          <div key={label}>
            <div className={cx("font-display text-2xl font-bold tabular", tone)}>{v == null ? "—" : fmt(v)}</div>
            <div className="text-[11px] text-muted">{label}</div>
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs text-muted">
        <DelayPill days={s.delay_days} />
        {s.lead_time_days != null && (
          <span>Actual lead time <b className="text-ink">{plural(s.lead_time_days, "day")}</b>
            {s.promised_lead_time_days != null && <> vs promised {s.promised_lead_time_days}
              {vsPromised > 0 && <b className="text-high"> ({plural(vsPromised, "day")} longer)</b>}
              {vsPromised < 0 && <b className="text-low"> ({plural(-vsPromised, "day")} shorter)</b>}</>}
          </span>
        )}
      </div>
    </div>
  );
}

function ReceiptCard({ receipt: r }) {
  const inspected = r.status === "ACCEPTED";
  const lots = r.lines.filter((l) => l.lot);
  return (
    <div className="rounded-2xl p-4 ring-1 ring-line">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="font-mono font-semibold">{r.number}</span>
        <Pill tone={inspected ? "low" : "medium"}>{inspected ? "inspected" : "awaiting inspection"}</Pill>
        <span className="text-xs text-muted">
          arrived {r.arrival_date} · {r.received_by_username}{r.delivery_note && ` · DN ${r.delivery_note}`}
          {inspected && ` · inspected by ${r.inspected_by_username}`}
        </span>
      </div>
      {inspected ? (
        <>
          <Comparison s={r.summary} />
          <div className="mt-3 space-y-1 text-xs">
            {r.lines.map((l) => (
              <div key={l.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="w-20 font-mono font-semibold">{l.product_sku}</span>
                <span className="text-muted">expected {fmt(l.quantity_expected)} · counted {fmt(l.quantity_received)}</span>
                {l.quantity_missing > 0 && <span className="font-semibold text-high">{fmt(l.quantity_missing)} missing</span>}
                {l.quantity_rejected > 0 && <span className="font-semibold text-medium">{fmt(l.quantity_rejected)} rejected ({l.reject_reason_display.toLowerCase()})</span>}
                {l.lot_number && <Link to={`/trace/${l.lot_number}`} className="font-mono text-accent hover:underline">{l.lot_number}</Link>}
              </div>
            ))}
          </div>
          {r.inspection_notes && <p className="mt-2 rounded-xl bg-field p-2 text-xs">{r.inspection_notes}</p>}
          {lots.length > 0 && (
            <Link to={`/labels?lots=${lots.map((l) => l.lot).join(",")}`} target="_blank"
                  className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"><Printer className="size-3.5" />Print lot labels</Link>
          )}
        </>
      ) : (
        <div className="flex items-center gap-2 text-sm text-muted">Expected {fmt(r.summary.expected)} units · <DelayPill days={r.summary.delay_days} /></div>
      )}
    </div>
  );
}

function AcceptedBanner({ receipt }) {
  const s = receipt.summary;
  const lots = receipt.lines.filter((l) => l.lot);
  return (
    <div className="rise flex flex-wrap items-center gap-4 rounded-3xl bg-low-soft p-5 ring-1 ring-low/20">
      <PackageCheck className="size-8 text-low" />
      <div className="flex-1">
        <div className="font-display text-lg font-bold text-low">{fmt(s.accepted)} units accepted into {receipt.location_code}</div>
        <div className="text-sm">
          {[s.missing && `${fmt(s.missing)} missing`, s.rejected && `${fmt(s.rejected)} rejected`].filter(Boolean).join(", ") || "Everything arrived as expected"}
          {s.missing || s.rejected ? " (still on order)." : "."} Print the labels, then put the goods away.
        </div>
      </div>
      {lots.length > 0 && (
        <Link to={`/labels?lots=${lots.map((l) => l.lot).join(",")}`} target="_blank"><Button><Printer className="size-4" />Print QR labels</Button></Link>
      )}
    </div>
  );
}

function SupplierPerformance({ supplier, name }) {
  const perf = useApi(() => api("inbound/supplier-performance/", { params: { supplier } }), [supplier]);
  const p = perf.data?.[0];
  const pct = (v) => (v == null ? "—" : `${fmt(v * 100, 0)}%`);
  return (
    <Panel code="M2" title={`${name}: delivery record`}>
      {perf.loading ? <Loading /> : !p ? (
        <p className="text-sm text-muted">No inspected deliveries from this supplier yet.</p>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-muted">Deliveries</dt><dd className="text-right font-mono">{p.deliveries}</dd>
            <dt className="text-muted">On time</dt><dd className={cx("text-right font-mono font-semibold", p.on_time_rate < 0.8 && "text-high")}>{pct(p.on_time_rate)}</dd>
            <dt className="text-muted">Average delay</dt><dd className="text-right font-mono">{p.avg_delay_days} days</dd>
            <dt className="text-muted">Average lead time</dt><dd className="text-right font-mono">{p.avg_lead_time_days ?? "—"} days</dd>
            <dt className="text-muted">Fill rate</dt><dd className={cx("text-right font-mono font-semibold", p.fill_rate < 0.95 && "text-medium")}>{pct(p.fill_rate)}</dd>
            <dt className="text-muted">Rejected</dt><dd className="text-right font-mono">{pct(p.rejection_rate)}</dd>
          </dl>
          <p className="mt-3 text-xs text-muted">Fill rate = units delivered ÷ units expected. These actual lead times are the data Model 2 learns from.</p>
        </>
      )}
    </Panel>
  );
}

/** What the supplier answered, its delivery notices, and Procurement's decision on a proposed date. */
function SupplierResponse({ po, canDecide, onChange }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (po.supplier_status === "NOT_SENT") return null;

  async function decide(accept) {
    setBusy(true); setError(null);
    try {
      await api(`inbound/purchase-orders/${po.id}/${accept ? "accept" : "decline"}-proposed-date/`, { method: "POST" });
      onChange();
    } catch (e) { setError(e); } finally { setBusy(false); }
  }

  const short = po.lines.filter((l) => l.quantity_confirmed != null && l.quantity_confirmed < l.quantity_ordered);
  return (
    <Panel code="SUPPLIER" title="Supplier response" actions={<Pill tone={SUPPLIER_TONE[po.supplier_status]}>{po.supplier_status_display}</Pill>}>
      <div className="space-y-3 text-sm">
        <div className="text-muted">
          Sent {po.sent_to_supplier_at ? new Date(po.sent_to_supplier_at).toLocaleString() : "—"}
          {po.supplier_responded_at && ` · answered ${new Date(po.supplier_responded_at).toLocaleString()} by ${po.supplier_responded_by_username}`}
        </div>
        {po.supplier_note && (
          <p className={cx("rounded-xl p-3", po.supplier_status === "REJECTED" ? "bg-high-soft text-high" : "bg-field")}>
            {po.supplier_status === "REJECTED" ? "Reason: " : ""}{po.supplier_note}
          </p>
        )}
        {po.supplier_status === "REJECTED" && canDecide && (
          <p className="text-muted">Cancel this order and buy from another supplier (the Replenishment page can propose one again).</p>
        )}
        {short.length > 0 && (
          <p className="font-medium text-medium">Confirmed less than ordered: {short.map((l) => `${l.product_sku} ${fmt(l.quantity_confirmed)} of ${fmt(l.quantity_ordered)}`).join(", ")}.</p>
        )}
        {po.proposed_delivery_date && (
          <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-medium-soft p-3">
            <span className="flex-1">The supplier proposes delivery on <b className="font-mono">{po.proposed_delivery_date}</b> instead of <span className="font-mono">{po.expected_date}</span>.</span>
            {canDecide && <>
              <Button className="px-3 py-1.5" disabled={busy} onClick={() => decide(true)}><Check className="size-3.5" />Accept new date</Button>
              <Button variant="ghost" className="px-3 py-1.5" disabled={busy} onClick={() => decide(false)}><X className="size-3.5" />Keep {po.expected_date}</Button>
            </>}
          </div>
        )}
        {po.shipment_notices?.length > 0 && (
          <div className="space-y-2">
            <div className="text-[13px] font-semibold text-muted">Delivery notices</div>
            {po.shipment_notices.map((n) => (
              <div key={n.id} className="flex flex-wrap items-center gap-2 rounded-2xl p-3 ring-1 ring-line">
                <span className="font-mono font-semibold">{n.number}</span>
                <Pill tone={NOTICE_TONE[n.status]}>{n.status_display}</Pill>
                <span className="text-xs text-muted">
                  {n.lines.map((l) => `${l.product_sku} × ${fmt(l.quantity)}`).join(", ")} · dispatch {n.dispatch_date} · arriving {n.expected_arrival_date}
                  {n.tracking_reference && ` · ${n.tracking_reference}`}{n.carrier && ` · ${n.carrier}`}
                </span>
              </div>
            ))}
          </div>
        )}
        <ErrorNote error={error} />
      </div>
    </Panel>
  );
}
