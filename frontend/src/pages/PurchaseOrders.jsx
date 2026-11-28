import { ArrowLeft, Check, PackageCheck, Plus, Printer, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiAll } from "../api";
import { useAuth } from "../auth";
import LinesEditor, { money } from "../components/LinesEditor";
import {
  Button, ErrorNote, Field, Loading, PageHeader, Panel, Pill, Segmented, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

export const PO_TONE = { DRAFT: "muted", APPROVED: "accent", PARTIAL: "medium", RECEIVED: "low", CANCELLED: "high" };

export default function PurchaseOrders() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const isManager = can("MANAGER");
  const [status, setStatus] = useState(isManager ? "" : "APPROVED");
  const [creating, setCreating] = useState(false);
  const list = useApi(() => api("inbound/purchase-orders/", { params: { status } }), [status]);

  return (
    <>
      <PageHeader code="Inbound" title="Purchase orders"
        subtitle={isManager
          ? "Order stock from suppliers. Approved orders are sent to the warehouse for receiving."
          : "Approved orders waiting for delivery. Open one to receive goods against it."}
        actions={isManager && <Button variant="accent" onClick={() => setCreating(true)}><Plus className="size-4" />New purchase order</Button>} />

      <div className={cx("grid gap-5", creating && "xl:grid-cols-[1fr_520px]")}>
        <Panel title="Orders" actions={
          <Segmented value={status} onChange={setStatus} options={[
            ...(isManager ? [["", "All"], ["DRAFT", "Draft"]] : []),
            ["APPROVED", "To receive"], ["PARTIAL", "Partial"], ["RECEIVED", "Received"],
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
                { key: "items", label: "Items", render: (po) => (
                  <span className="text-sm">{po.lines.map((l) => l.product_sku).join(", ")}</span>
                ) },
                { key: "progress", label: "Received", render: (po) => <ReceivedBar lines={po.lines} /> },
                { key: "expected_date", label: "Expected", className: "font-mono text-xs", render: (po) => po.expected_date || "—" },
                { key: "total_value", label: "Value", align: "right", render: (po) => money(po.total_value) },
                { key: "status", label: "Status", render: (po) => <Pill tone={PO_TONE[po.status]}>{po.status_display}</Pill> },
              ]} />
          )}
        </Panel>
        {creating && <NewPurchaseOrder onClose={() => setCreating(false)}
                                       onCreated={(po) => navigate(`/purchase-orders/${po.id}`)} />}
      </div>
    </>
  );
}

function ReceivedBar({ lines }) {
  const ordered = lines.reduce((s, l) => s + l.quantity_ordered, 0);
  const received = lines.reduce((s, l) => s + l.quantity_received, 0);
  const pct = ordered ? received / ordered : 0;
  return (
    <div className="flex items-center gap-2">
      <span className="h-1.5 w-20 overflow-hidden rounded-full bg-line">
        <span className="block h-full rounded-full bg-low" style={{ width: `${pct * 100}%` }} />
      </span>
      <span className="font-mono text-xs text-muted">{fmt(received)}/{fmt(ordered)}</span>
    </div>
  );
}

function NewPurchaseOrder({ onClose, onCreated, initial }) {
  const suppliers = useApi(() => apiAll("suppliers/", { is_active: true }));
  const [supplier, setSupplier] = useState(initial?.supplier || "");
  const [offers, setOffers] = useState([]);
  const [lines, setLines] = useState(initial?.lines || [{ product: "", quantity_ordered: "" }]);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setOffers([]);
    if (supplier) apiAll("supplier-products/", { supplier }).then(setOffers).catch(() => {});
  }, [supplier]);

  const options = useMemo(() => offers.map((o) => ({
    id: o.product, label: o.product_sku, min: o.min_order_qty, price: o.unit_price,
    hint: `${money(o.unit_price)} each · min. order ${fmt(o.min_order_qty)} · promised ${o.promised_lead_time_days} days`,
  })), [offers]);
  const total = lines.reduce((s, l) => {
    const o = options.find((x) => String(x.id) === String(l.product));
    return s + (o ? Number(o.price) * Number(l.quantity_ordered || 0) : 0);
  }, 0);

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const po = await api("inbound/purchase-orders/", { method: "POST", body: {
        supplier: Number(supplier), notes,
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
          ? <LinesEditor lines={lines} onChange={setLines} options={options} qtyKey="quantity_ordered" />
          : <div className="text-sm text-muted">This supplier has no products set up.</div>)}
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
  const [lastReceipt, setLastReceipt] = useState(null);

  async function act(action) {
    if (action === "cancel" && !window.confirm("Cancel this purchase order?")) return;
    setBusy(true);
    setError(null);
    try {
      await api(`inbound/purchase-orders/${id}/${action}/`, { method: "POST" });
      po.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (po.loading && !po.data) return <Loading />;
  if (po.error) return <ErrorNote error={po.error} />;
  const p = po.data;
  const canReceive = can("STOREKEEPER") && ["APPROVED", "PARTIAL"].includes(p.status);

  return (
    <>
      <Link to="/purchase-orders" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Purchase orders
      </Link>
      <PageHeader code={`${p.supplier_code} · ${p.warehouse_code}`} title={`${p.number} · ${p.supplier_name}`}
        actions={<>
          <Pill tone={PO_TONE[p.status]} className="px-3.5 py-1.5 text-sm">{p.status_display}</Pill>
          {can("MANAGER") && p.status === "DRAFT" && <Button variant="accent" disabled={busy} onClick={() => act("approve")}><Check className="size-4" />Approve and send</Button>}
          {can("MANAGER") && ["DRAFT", "APPROVED"].includes(p.status) && <Button variant="ghost" disabled={busy} onClick={() => act("cancel")}><X className="size-4" />Cancel</Button>}
        </>} />
      <ErrorNote error={error} />

      <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
        <div className="space-y-5">
          {canReceive
            ? <ReceiveForm po={p} onReceived={(r) => { setLastReceipt(r); po.reload(); receipts.reload(); }} />
            : (
              <Panel title="Lines">
                <Table rows={p.lines} columns={[
                  { key: "product_sku", label: "Product", render: (l) => <div className="pl-1.5"><div className="font-mono font-semibold">{l.product_sku}</div><div className="text-xs text-muted">{l.product_name}</div></div> },
                  { key: "quantity_ordered", label: "Ordered", align: "right", render: (l) => fmt(l.quantity_ordered) },
                  { key: "quantity_received", label: "Received", align: "right", render: (l) => fmt(l.quantity_received) },
                  { key: "quantity_outstanding", label: "Outstanding", align: "right", render: (l) => fmt(l.quantity_outstanding) },
                  { key: "unit_price", label: "Unit price", align: "right", render: (l) => money(l.unit_price) },
                  { key: "value", label: "Value", align: "right", render: (l) => money(l.unit_price * l.quantity_ordered) },
                ]} />
              </Panel>
            )}
          {lastReceipt && <ReceiptDone receipt={lastReceipt} />}
          <Panel title="Goods receipts">
            {receipts.loading ? <Loading /> : (
              <Table rows={receipts.data?.results} empty="Nothing received yet." columns={[
                { key: "number", label: "Receipt", render: (r) => <span className="pl-1.5 font-mono font-semibold">{r.number}</span> },
                { key: "received_at", label: "Received", className: "text-xs", render: (r) => `${new Date(r.received_at).toLocaleString()} · ${r.received_by_username}` },
                { key: "lines", label: "Lots", render: (r) => (
                  <div className="space-y-0.5 text-xs">{r.lines.map((l) => (
                    <div key={l.id}><Link to={`/trace/${l.lot_number}`} className="font-mono font-semibold text-accent hover:underline">{l.lot_number}</Link> · {l.product_sku} × {fmt(l.quantity)}</div>
                  ))}</div>
                ) },
                { key: "lead_time_days", label: "Lead time", align: "right", render: (r) => r.lead_time_days == null ? "—" : `${r.lead_time_days} d` },
                { key: "labels", label: "", render: (r) => (
                  <Link to={`/labels?lots=${r.lines.map((l) => l.lot).join(",")}`} target="_blank"
                        className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"><Printer className="size-3.5" />Labels</Link>
                ) },
              ]} />
            )}
          </Panel>
        </div>

        <Panel title="Details">
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-muted">Created</dt><dd className="text-right">{new Date(p.created_at).toLocaleDateString()} · {p.created_by_username}</dd>
            <dt className="text-muted">Approved</dt><dd className="text-right">{p.approved_at ? `${new Date(p.approved_at).toLocaleDateString()} · ${p.approved_by_username}` : "—"}</dd>
            <dt className="text-muted">Order date</dt><dd className="text-right font-mono">{p.order_date || "—"}</dd>
            <dt className="text-muted">Expected</dt><dd className="text-right font-mono">{p.expected_date || "—"}</dd>
            <dt className="text-muted">Value</dt><dd className="text-right font-mono font-semibold">{money(p.total_value)}</dd>
          </dl>
          {p.notes && <p className="mt-4 rounded-xl bg-field p-3 text-sm">{p.notes}</p>}
        </Panel>
      </div>
    </>
  );
}

function ReceiveForm({ po, onReceived }) {
  const open = po.lines.filter((l) => l.quantity_outstanding > 0);
  const [rows, setRows] = useState(() => Object.fromEntries(open.map((l) => [l.id, { quantity: l.quantity_outstanding, lot_number: "", expiry_date: "" }])));
  const [deliveryNote, setDeliveryNote] = useState("");
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (id, k, v) => setRows((r) => ({ ...r, [id]: { ...r[id], [k]: v } }));

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const receipt = await api(`inbound/purchase-orders/${po.id}/receive/`, { method: "POST", body: {
        delivery_note: deliveryNote,
        lines: open.map((l) => ({
          po_line: l.id, quantity: Number(rows[l.id].quantity || 0),
          lot_number: rows[l.id].lot_number || undefined, expiry_date: rows[l.id].expiry_date || null,
        })),
      } });
      onReceived(receipt);
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel code="GRN" title="Receive goods">
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm text-muted">Enter what actually arrived. Partial deliveries are fine; the rest stays outstanding. Each line becomes a lot with its own QR label.</p>
        <div className="space-y-3">
          {open.map((l) => (
            <div key={l.id} className="grid gap-3 rounded-2xl bg-field p-3 ring-1 ring-line sm:grid-cols-[1.3fr_110px_1fr_150px]">
              <div>
                <div className="font-mono text-sm font-semibold">{l.product_sku}</div>
                <div className="text-xs text-muted">{l.product_name} · {fmt(l.quantity_outstanding)} outstanding</div>
              </div>
              <Field label="Quantity">
                <input className={cx(inputClass, "bg-panel font-mono")} type="number" min="0" max={l.quantity_outstanding}
                       value={rows[l.id].quantity} onChange={(e) => set(l.id, "quantity", e.target.value)} />
              </Field>
              <Field label="Supplier lot no.">
                <input className={cx(inputClass, "bg-panel font-mono")} placeholder="auto" value={rows[l.id].lot_number}
                       onChange={(e) => set(l.id, "lot_number", e.target.value)} />
              </Field>
              <Field label="Expiry date">
                <input className={cx(inputClass, "bg-panel")} type="date" value={rows[l.id].expiry_date}
                       onChange={(e) => set(l.id, "expiry_date", e.target.value)} />
              </Field>
            </div>
          ))}
        </div>
        <Field label="Delivery note number"><input className={inputClass} value={deliveryNote} onChange={(e) => setDeliveryNote(e.target.value)} /></Field>
        <ErrorNote error={error} />
        <Button variant="accent" disabled={saving}><PackageCheck className="size-4" />{saving ? "Receiving…" : "Confirm receipt"}</Button>
      </form>
    </Panel>
  );
}

function ReceiptDone({ receipt }) {
  return (
    <div className="rise flex flex-wrap items-center gap-4 rounded-3xl bg-low-soft p-5 ring-1 ring-low/20">
      <PackageCheck className="size-8 text-low" />
      <div className="flex-1">
        <div className="font-display text-lg font-bold text-low">{receipt.number} received into {receipt.location_code}</div>
        <div className="text-sm">{receipt.lines.length} lot{receipt.lines.length > 1 ? "s" : ""} created. Print the labels, stick them on the goods, then put them away.</div>
      </div>
      <Link to={`/labels?lots=${receipt.lines.map((l) => l.lot).join(",")}`} target="_blank">
        <Button><Printer className="size-4" />Print QR labels</Button>
      </Link>
    </div>
  );
}
