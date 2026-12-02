import { AlertTriangle, CheckCircle2, ChevronDown, PackageOpen, Send, Truck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, Empty, ErrorNote, Field, Loading, PageHeader, Panel, Pill, PRIORITY_TONE, Segmented, cx, fmt, inputClass } from "../components/ui";
import { useApi } from "../useApi";
import { useLiveReload } from "../live";

const TABS = [["ready", "Ready to ship"], ["CREATED", "To dispatch"], ["DISPATCHED", "On the way"], ["late", "Late"], ["DELIVERED", "Delivered"]];

export default function Shipments() {
  const { can } = useAuth();
  const canAct = can("DISPATCHER");
  const [tab, setTab] = useState("ready");
  const data = useApi(() => (tab === "ready"
    ? api("outbound/sales-orders/", { params: { status: "PACKED" } })
    : api("outbound/shipments/", { params: tab === "late" ? { late: "true" } : { status: tab } })), [tab]);
  useLiveReload(data.reload);
  const rows = (data.data?.results || []).filter((r) => tab !== "ready" || !r.shipment);

  return (
    <>
      <PageHeader code="Outbound" title="Shipments"
                  subtitle="Packed orders ready to leave, shipments on the way, and delivery confirmation. Confirmed delivery dates feed the late-delivery alerts." />
      <div className="rise mb-5"><Segmented value={tab} onChange={setTab} options={TABS} /></div>
      <ErrorNote error={data.error} />
      {data.loading ? <Loading /> : !rows.length ? <Panel><Empty>Nothing here.</Empty></Panel> : (
        <div className="grid gap-4 lg:grid-cols-2">
          {rows.map((r, i) => tab === "ready"
            ? <ReadyCard key={r.id} so={r} canAct={canAct} onDone={data.reload} delay={i * 40} />
            : <ShipmentCard key={r.id} sh={r} canAct={canAct} onDone={data.reload} delay={i * 40} />)}
        </div>
      )}
    </>
  );
}

function Card({ children, late, delay }) {
  return (
    <div className={cx("rise rounded-3xl bg-panel p-5 shadow-card ring-1", late ? "ring-high/40" : "ring-line/60")}
         style={{ animationDelay: `${delay}ms` }}>
      {children}
    </div>
  );
}

function ReadyCard({ so, canAct, onDone, delay }) {
  const [form, setForm] = useState({ carrier: "", vehicle: "", tracking_number: "" });
  const [open, setOpen] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function create(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("outbound/shipments/", { method: "POST", body: { sales_order: so.id, ...form } });
      onDone();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Card delay={delay}>
      <Header icon={PackageOpen} title={so.number} subtitle={so.customer_name} priority={so.priority} promised={so.promised_date} />
      <Items lines={so.lines} />
      <div className="mt-2 text-xs text-muted">
        Packed: <b className="text-ink">{fmt(so.packages)} package{so.packages === 1 ? "" : "s"}</b>
        {so.package_weight_kg && `, ${fmt(so.package_weight_kg, 1)} kg`} by {so.packed_by_username}{so.packing_notes && ` · ${so.packing_notes}`}
      </div>
      {canAct && (open ? (
        <form onSubmit={create} className="mt-4 space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Carrier"><input className={inputClass} value={form.carrier} placeholder="Own fleet" onChange={(e) => setForm({ ...form, carrier: e.target.value })} /></Field>
            <Field label="Vehicle / driver"><input className={inputClass} value={form.vehicle} placeholder="RAB 123 A" onChange={(e) => setForm({ ...form, vehicle: e.target.value })} /></Field>
          </div>
          <Field label="Tracking number"><input className={inputClass} value={form.tracking_number} onChange={(e) => setForm({ ...form, tracking_number: e.target.value })} /></Field>
          <ErrorNote error={error} />
          <div className="flex gap-2">
            <Button disabled={busy}><Truck className="size-4" />Create shipment</Button>
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          </div>
        </form>
      ) : <Button className="mt-4" variant="accent" onClick={() => setOpen(true)}><Truck className="size-4" />Create shipment</Button>)}
    </Card>
  );
}

function ShipmentCard({ sh, canAct, onDone, delay }) {
  const today = new Date().toISOString().slice(0, 10);
  const [delivery, setDelivery] = useState({ delivered_date: today, received_by_name: "" });
  const [confirming, setConfirming] = useState(false);
  const [showLots, setShowLots] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function act(path, body) {
    setBusy(true);
    setError(null);
    try {
      await api(`outbound/shipments/${sh.id}/${path}/`, { method: "POST", body });
      onDone();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Card late={sh.is_late && sh.status !== "DELIVERED"} delay={delay}>
      <Header icon={Truck} title={sh.number} subtitle={`${sh.so_number} · ${sh.customer_name}`} priority={sh.priority} promised={sh.promised_date}
              badge={sh.status === "DELIVERED"
                ? <Pill tone={sh.days_late ? "medium" : "low"}>{sh.days_late ? `delivered ${sh.days_late} d late` : "on time"}</Pill>
                : sh.is_late && <Pill tone="high"><AlertTriangle className="size-3" />{sh.days_late} d late</Pill>} />
      <dl className="mt-3 grid grid-cols-2 gap-y-1 text-sm">
        <dt className="text-muted">Carrier</dt><dd className="text-right">{[sh.carrier, sh.vehicle].filter(Boolean).join(" · ") || "—"}</dd>
        {sh.tracking_number && <><dt className="text-muted">Tracking</dt><dd className="text-right font-mono">{sh.tracking_number}</dd></>}
        {sh.dispatched_at && <><dt className="text-muted">Dispatched</dt><dd className="text-right">{new Date(sh.dispatched_at).toLocaleString()}</dd></>}
        {sh.delivered_date && <><dt className="text-muted">Delivered</dt><dd className="text-right font-mono">{sh.delivered_date}{sh.received_by_name && ` · ${sh.received_by_name}`}</dd></>}
        {sh.customer_address && <><dt className="text-muted">Address</dt><dd className="text-right">{sh.customer_address}</dd></>}
      </dl>
      <Items lines={sh.lines} />
      <button type="button" onClick={() => setShowLots(!showLots)} className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-accent">
        <ChevronDown className={cx("size-3.5 transition-transform", showLots && "rotate-180")} />Lots in this shipment
      </button>
      {showLots && (
        <div className="mt-2 space-y-1 rounded-2xl bg-field p-3 text-xs">
          {sh.lots.map((l, i) => (
            <div key={i} className="flex justify-between">
              <span>{l.lot_number ? <Link to={`/trace/${l.lot_number}`} className="font-mono font-semibold text-accent hover:underline">{l.lot_number}</Link> : "—"} · {l.product_sku}{l.expiry_date && ` · exp ${l.expiry_date}`}</span>
              <span className="font-mono">{fmt(l.quantity)}</span>
            </div>
          ))}
        </div>
      )}
      <ErrorNote error={error} />
      {canAct && sh.status === "CREATED" && (
        <Button className="mt-4" variant="accent" disabled={busy} onClick={() => act("dispatch")}><Send className="size-4" />Dispatch now</Button>
      )}
      {canAct && sh.status === "DISPATCHED" && (confirming ? (
        <form onSubmit={(e) => { e.preventDefault(); act("confirm-delivery", delivery); }} className="mt-4 space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Actual delivery date"><input className={inputClass} type="date" max={today} required value={delivery.delivered_date} onChange={(e) => setDelivery({ ...delivery, delivered_date: e.target.value })} /></Field>
            <Field label="Received by"><input className={inputClass} value={delivery.received_by_name} onChange={(e) => setDelivery({ ...delivery, received_by_name: e.target.value })} /></Field>
          </div>
          <div className="flex gap-2">
            <Button disabled={busy}><CheckCircle2 className="size-4" />Confirm delivery</Button>
            <Button type="button" variant="ghost" onClick={() => setConfirming(false)}>Cancel</Button>
          </div>
        </form>
      ) : <Button className="mt-4" onClick={() => setConfirming(true)}><CheckCircle2 className="size-4" />Confirm delivery</Button>)}
    </Card>
  );
}

function Header({ icon: Icon, title, subtitle, priority, promised, badge }) {
  const late = promised < new Date().toISOString().slice(0, 10);
  return (
    <div className="flex items-start gap-3">
      <div className="grid size-11 shrink-0 place-items-center rounded-2xl bg-chrome text-chrome-ink"><Icon className="size-5" /></div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-lg font-bold">{title}</span>
          <Pill tone={PRIORITY_TONE[priority]}>{priority.toLowerCase()}</Pill>
          {badge}
        </div>
        <div className="text-sm text-muted">{subtitle} · promised <span className={cx("font-mono", late && "font-semibold text-high")}>{promised}</span></div>
      </div>
    </div>
  );
}

function Items({ lines }) {
  return (
    <div className="mt-3 flex flex-wrap gap-1.5">
      {lines.map((l) => <Pill key={l.id} tone="accent">{l.product_sku} × {fmt(l.quantity)}</Pill>)}
    </div>
  );
}
