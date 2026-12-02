import { ArrowLeft, CheckCircle2, MapPin, Package, PartyPopper } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import Scanner from "../components/Scanner";
import {
  Button, Empty, ErrorNote, Field, Loading, PageHeader, Panel, Pill, PRIORITY_TONE, Segmented, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";
import { useLiveReload } from "../live";

const PRIORITY_ORDER = { HIGH: 0, NORMAL: 1, LOW: 2 };

export default function Picking() {
  const navigate = useNavigate();
  const [status, setStatus] = useState("OPEN");
  const list = useApi(() => (status === "PACK" ? Promise.resolve({ results: [] })
    : api("outbound/pick-lists/", { params: { status } })), [status]);
  useLiveReload(list.reload);
  const rows = [...(list.data?.results || [])].sort((a, b) =>
    PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.promised_date.localeCompare(b.promised_date));

  return (
    <>
      <PageHeader code="Warehouse" title="Picking & packing"
                  subtitle="Pick lists from allocated customer orders, most urgent first: scan each lot's QR label to confirm the pick. Then pack the order so Dispatch can ship it." />
      <div className="rise mb-5"><Segmented value={status} onChange={setStatus} options={[["OPEN", "To pick"], ["PACK", "To pack"], ["COMPLETED", "Picked"]]} /></div>
      {status === "PACK" ? <PackingQueue /> : (
      <Panel title="Pick lists">
        <ErrorNote error={list.error} />
        {list.loading ? <Loading /> : (
          <Table rows={rows} onRowClick={(pl) => navigate(`/picking/${pl.id}`)} empty="Nothing to pick right now."
            columns={[
              { key: "number", label: "Pick list", render: (pl) => <span className="pl-1.5 font-mono font-semibold">{pl.number}</span> },
              { key: "so_number", label: "Order", render: (pl) => <div><div className="font-mono text-sm">{pl.so_number}</div><div className="text-xs text-muted">{pl.customer_name}</div></div> },
              { key: "priority", label: "Priority", render: (pl) => <Pill tone={PRIORITY_TONE[pl.priority]}>{pl.priority.toLowerCase()}</Pill> },
              { key: "promised_date", label: "Promised", className: "font-mono text-xs" },
              { key: "progress", label: "Progress", render: (pl) => (
                <div className="flex items-center gap-2">
                  <span className="h-1.5 w-20 overflow-hidden rounded-full bg-line"><span className="block h-full rounded-full bg-low" style={{ width: `${(pl.lines_picked / pl.lines_total) * 100}%` }} /></span>
                  <span className="font-mono text-xs text-muted">{pl.lines_picked}/{pl.lines_total}</span>
                </div>
              ) },
              { key: "method", label: "Rule", render: (pl) => <Pill tone="dark">{pl.method}</Pill> },
            ]} />
        )}
      </Panel>
      )}
    </>
  );
}

/** Picked orders waiting to be packed (Warehouse Staff record packages and weight). */
function PackingQueue() {
  const { can } = useAuth();
  const list = useApi(() => api("outbound/sales-orders/", { params: { status: "PICKED" } }));
  useLiveReload(list.reload);
  const rows = [...(list.data?.results || [])].sort((a, b) =>
    PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.promised_date.localeCompare(b.promised_date));
  if (list.loading) return <Loading />;
  if (!rows.length) return <Panel><Empty>Nothing to pack. Orders appear here when their picking is complete.</Empty></Panel>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {rows.map((so) => <PackCard key={so.id} so={so} canPack={can("STOREKEEPER")} onDone={list.reload} />)}
    </div>
  );
}

function PackCard({ so, canPack, onDone }) {
  const [form, setForm] = useState({ packages: 1, package_weight_kg: "", packing_notes: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  async function submit(e) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await api(`outbound/sales-orders/${so.id}/pack/`, { method: "POST", body: {
        packages: Number(form.packages), package_weight_kg: form.package_weight_kg || null, packing_notes: form.packing_notes,
      } });
      onDone();
    } catch (err) { setError(err); setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="rise rounded-3xl bg-panel p-5 shadow-card ring-1 ring-line/60">
      <div className="flex items-start gap-3">
        <div className="grid size-11 shrink-0 place-items-center rounded-2xl bg-chrome text-chrome-ink"><Package className="size-5" /></div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-lg font-bold">{so.number}</span>
            <Pill tone={PRIORITY_TONE[so.priority]}>{so.priority.toLowerCase()}</Pill>
          </div>
          <div className="text-sm text-muted">{so.customer_name} · promised <span className="font-mono">{so.promised_date}</span></div>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {so.lines.map((l) => <Pill key={l.id} tone="accent">{l.product_sku} × {fmt(l.quantity)}</Pill>)}
      </div>
      {canPack && (
        <div className="mt-4 space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Packages"><input className={cx(inputClass, "font-mono")} type="number" min="1" required value={form.packages} onChange={(e) => setForm({ ...form, packages: e.target.value })} /></Field>
            <Field label="Total weight (kg)"><input className={cx(inputClass, "font-mono")} type="number" step="0.1" min="0" value={form.package_weight_kg} onChange={(e) => setForm({ ...form, package_weight_kg: e.target.value })} /></Field>
          </div>
          <Field label="Notes"><input className={inputClass} value={form.packing_notes} placeholder="Fragile, keep upright…" onChange={(e) => setForm({ ...form, packing_notes: e.target.value })} /></Field>
          <ErrorNote error={error} />
          <Button variant="accent" disabled={busy}><Package className="size-4" />{busy ? "Saving…" : "Packed, ready to ship"}</Button>
        </div>
      )}
    </form>
  );
}

export function PickListScreen() {
  const { id } = useParams();
  const { can } = useAuth();
  const pl = useApi(() => api(`outbound/pick-lists/${id}/`), [id]);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null); // {ok, text}

  async function onScan(code) {
    const data = pl.data;
    const lotNumber = code.replace(/^LOT:/i, "");
    const line = data.lines.find((l) => !l.picked_at && l.lot_number === lotNumber)
      || data.lines.find((l) => !l.picked_at && !l.lot_number);
    if (!line) {
      const done = data.lines.find((l) => l.lot_number === lotNumber);
      setFeedback({ ok: false, text: done ? `${lotNumber} is already picked.` : `${lotNumber} is not on this pick list.` });
      return;
    }
    setBusy(true);
    try {
      const updated = await api(`outbound/pick-lists/${id}/pick/`, { method: "POST", body: { line: line.id, scanned_code: code } });
      setFeedback({ ok: true, text: `Picked ${fmt(line.quantity)} × ${line.product_sku} from ${line.location_code} (lot ${line.lot_number}).` });
      pl.reload();
      if (updated.status === "COMPLETED") setFeedback({ ok: true, done: true, text: `${updated.number} complete. Pack the order under "To pack" so Dispatch can ship it.` });
    } catch (e) {
      setFeedback({ ok: false, text: e.message });
    } finally {
      setBusy(false);
    }
  }

  if (pl.loading && !pl.data) return <Loading />;
  if (pl.error) return <ErrorNote error={pl.error} />;
  const p = pl.data;
  const next = p.lines.find((l) => !l.picked_at);
  const canPick = can("STOREKEEPER") && p.status === "OPEN";

  return (
    <>
      <Link to="/picking" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Pick lists
      </Link>
      <PageHeader code={`${p.so_number} · ${p.customer_name} · ${p.method}`} title={`Pick ${p.number}`}
                  actions={<Pill tone={PRIORITY_TONE[p.priority]} className="px-3.5 py-1.5 text-sm">{p.priority.toLowerCase()} priority</Pill>} />

      <div className="grid gap-5 xl:grid-cols-[420px_minmax(0,1fr)]">
        <div className="space-y-5">
          {canPick && next && (
            <Panel code="NEXT" title="Go to">
              <div className="flex items-center gap-4">
                <div className="grid size-16 place-items-center rounded-2xl bg-accent text-accent-ink"><MapPin className="size-7" /></div>
                <div>
                  <div className="font-mono text-3xl font-bold">{next.location_code}</div>
                  <div className="text-sm text-muted">Take <b className="text-ink">{fmt(next.quantity)}</b> × {next.product_sku} · lot <span className="font-mono">{next.lot_number || "—"}</span></div>
                </div>
              </div>
              <div className="mt-5">
                <Scanner onScan={onScan} busy={busy} placeholder="Scan the lot's QR label" />
              </div>
            </Panel>
          )}
          {feedback && (
            <div className={cx("rise flex items-start gap-3 rounded-2xl p-4 text-sm font-medium ring-1",
                               feedback.ok ? "bg-low-soft text-low ring-low/20" : "bg-high-soft text-high ring-high/20")}>
              {feedback.done ? <PartyPopper className="size-5 shrink-0" /> : feedback.ok ? <CheckCircle2 className="size-5 shrink-0" /> : null}
              {feedback.text}
            </div>
          )}
          {p.status === "COMPLETED" && !feedback && (
            <div className="rounded-2xl bg-low-soft p-4 text-sm font-medium text-low">This pick list is complete.</div>
          )}
        </div>

        <Panel title="Lines" actions={<Pill tone={p.status === "COMPLETED" ? "low" : "accent"}>{p.lines_picked}/{p.lines_total} picked</Pill>}>
          <div className="space-y-2">
            {p.lines.map((l) => (
              <div key={l.id} className={cx("flex items-center gap-4 rounded-2xl p-3 ring-1 transition-all",
                                            l.picked_at ? "bg-low-soft/50 ring-low/20" : l === next ? "bg-accent-soft/50 ring-accent" : "ring-line")}>
                <div className={cx("grid size-10 place-items-center rounded-xl font-mono text-sm font-bold",
                                   l.picked_at ? "bg-low text-white" : "bg-field ring-1 ring-line")}>
                  {l.picked_at ? <CheckCircle2 className="size-5" /> : l.sequence + 1}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="font-mono font-semibold">{l.location_code} <span className="font-normal text-muted">→</span> {l.product_sku}</div>
                  <div className="text-xs text-muted">Lot {l.lot_number || "—"}{l.expiry_date && ` · expires ${l.expiry_date}`}{l.picked_at && ` · picked by ${l.picked_by_username}`}</div>
                </div>
                <div className="font-display text-2xl font-bold">{fmt(l.quantity)}</div>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </>
  );
}
