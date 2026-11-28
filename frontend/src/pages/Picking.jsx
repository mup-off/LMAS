import { ArrowLeft, CheckCircle2, MapPin, PartyPopper } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import Scanner from "../components/Scanner";
import { ErrorNote, Loading, PageHeader, Panel, Pill, PRIORITY_TONE, Segmented, Table, cx, fmt } from "../components/ui";
import { useApi } from "../useApi";
import { useLiveReload } from "../live";

const PRIORITY_ORDER = { HIGH: 0, NORMAL: 1, LOW: 2 };

export default function Picking() {
  const navigate = useNavigate();
  const [status, setStatus] = useState("OPEN");
  const list = useApi(() => api("outbound/pick-lists/", { params: { status } }), [status]);
  useLiveReload(list.reload);
  const rows = [...(list.data?.results || [])].sort((a, b) =>
    PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.promised_date.localeCompare(b.promised_date));

  return (
    <>
      <PageHeader code="Warehouse" title="Picking"
                  subtitle="Pick lists created from allocated sales orders, most urgent first. Open one and scan each lot's QR label to confirm the pick." />
      <Panel title="Pick lists" actions={<Segmented value={status} onChange={setStatus} options={[["OPEN", "To pick"], ["COMPLETED", "Done"]]} />}>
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
    </>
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
      if (updated.status === "COMPLETED") setFeedback({ ok: true, done: true, text: `${updated.number} complete. The order is ready to ship.` });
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
