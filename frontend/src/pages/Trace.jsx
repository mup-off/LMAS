import { ArrowRight, Factory, Printer, Store, Warehouse } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import Scanner from "../components/Scanner";
import { Button, Empty, ErrorNote, Loading, PageHeader, Panel, Pill, fmt } from "../components/ui";
import { useLiveReload } from "../live";
import { MoveRoute, TypeTag } from "./Inventory";

export default function Trace() {
  const { lotNumber } = useParams();
  const navigate = useNavigate();
  const [state, setState] = useState({ data: null, error: null, loading: false });

  const load = useCallback(() => {
    if (!lotNumber) return;
    setState((s) => ({ ...s, error: null, loading: !s.data }));
    api(`inventory/lots/by-number/${encodeURIComponent(lotNumber)}/`)
      .then((lot) => api(`inventory/lots/${lot.id}/trace/`))
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((error) => setState({
        data: null, loading: false,
        error: error.status === 404 ? new Error(`No lot found for “${lotNumber}”.`) : error,
      }));
  }, [lotNumber]);

  useEffect(() => { setState({ data: null, error: null, loading: false }); load(); }, [load]);
  useLiveReload(load);

  const t = state.data;
  return (
    <>
      <PageHeader code="Traceability" title="Lot trace"
                  subtitle="Scan a lot's QR label (or type its number) to follow it from the supplier, through the warehouse, to the customer." />
      <div className="rise mb-6 max-w-xl">
        <Scanner onScan={(code) => navigate(`/trace/${code.replace(/^LOT:/i, "")}`)}
                 placeholder="L-000123 or LOT:L-000123" autoFocus={!lotNumber} />
      </div>

      <ErrorNote error={state.error} />
      {state.loading && <Loading />}
      {t && (
        <div className="space-y-5">
          <Journey trace={t} />
          <div className="grid gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
            <Panel title={t.lot.lot_number} actions={
              <Link to={`/labels?lots=${t.lot.id}`} target="_blank"><Button variant="ghost" className="px-3 py-1.5"><Printer className="size-3.5" />Label</Button></Link>
            }>
              <dl className="grid grid-cols-2 gap-y-2 text-sm">
                <dt className="text-muted">Product</dt><dd className="text-right font-mono">{t.lot.product_sku}</dd>
                <dt className="text-muted">Expiry</dt><dd className="text-right font-mono">{t.lot.expiry_date || "—"}</dd>
                <dt className="text-muted">QR payload</dt><dd className="text-right font-mono text-xs">{t.lot.qr_payload}</dd>
                <dt className="text-muted">Created</dt><dd className="text-right font-mono text-xs">{new Date(t.lot.created_at).toLocaleDateString()}</dd>
              </dl>
              <div className="mt-5 mb-1 text-[13px] font-semibold text-muted">Current stock</div>
              {t.current_stock.length ? t.current_stock.map((s) => (
                <div key={s.location} className="flex justify-between border-b border-line py-1.5 text-sm">
                  <span className="font-mono">{s.warehouse_code}/{s.location_code}</span>
                  <span className="font-mono font-semibold">{fmt(s.quantity)}</span>
                </div>
              )) : <div className="py-2 text-sm text-muted">None left in the warehouse.</div>}
            </Panel>

            <Panel title="Movement history">
              {t.movements.length ? (
                <ol className="relative ml-2 border-l-2 border-dashed border-line">
                  {t.movements.map((m, i) => (
                    <li key={m.id} className="rise relative pb-5 pl-6" style={{ animationDelay: `${i * 50}ms` }}>
                      <span className="absolute top-0.5 -left-[9px] size-4 rounded-full border-4 border-panel bg-accent shadow-[0_0_0_2px_var(--color-accent-soft)]" />
                      <div className="flex flex-wrap items-center gap-2">
                        <TypeTag type={m.movement_type} />
                        <span className="font-mono text-sm font-semibold">{fmt(m.quantity)}</span>
                        <MoveRoute m={m} />
                      </div>
                      <div className="mt-0.5 text-xs text-muted">
                        {new Date(m.created_at).toLocaleString()} · {m.username}
                        {m.reference && ` · ${m.reference}`}{m.reason_code && ` · ${m.reason_code}`}
                      </div>
                    </li>
                  ))}
                </ol>
              ) : <Empty>No movements for this lot.</Empty>}
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}

/** Supplier → warehouse → customers, in one row. */
function Journey({ trace }) {
  const o = trace.origin || {};
  const onHand = trace.current_stock.reduce((s, x) => s + x.quantity, 0);
  return (
    <div className="rise grid items-stretch gap-3 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto_minmax(0,1.3fr)]">
      <Stage icon={Factory} label="Supplier">
        <div className="font-semibold">{o.supplier || "Unknown"}</div>
        {o.po_number ? (
          <div className="mt-1 space-y-0.5 text-xs text-muted">
            <div><Link to="/purchase-orders" className="font-mono text-accent hover:underline">{o.po_number}</Link> · ordered {o.order_date}</div>
            <div><span className="font-mono">{o.receipt_number}</span> · {fmt(o.quantity)} accepted, arrived {o.received_at}
              {o.quantity_rejected > 0 && <>, {fmt(o.quantity_rejected)} rejected</>}</div>
            {o.delay_days != null && (
              <div>{o.delay_days > 0 ? <b className="text-high">{o.delay_days} days late</b> : o.delay_days < 0 ? `${-o.delay_days} days early` : "On time"}
                {o.expected_date && ` (expected ${o.expected_date})`}</div>
            )}
            {o.lead_time_days != null && <div>Actual lead time <b className="text-ink">{o.lead_time_days} days</b></div>}
          </div>
        ) : <div className="mt-1 text-xs text-muted">Opening stock (no purchase order)</div>}
      </Stage>
      <Arrow />
      <Stage icon={Warehouse} label="Warehouse">
        <div className="font-display text-3xl font-bold">{fmt(onHand)}</div>
        <div className="text-xs text-muted">units still on hand · {trace.movements.length} movements</div>
      </Stage>
      <Arrow />
      <Stage icon={Store} label="Customers">
        {trace.destinations.length ? (
          <div className="space-y-1.5">
            {trace.destinations.map((d) => (
              <div key={d.so_number} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold">{d.customer}</span>
                <span className="font-mono text-xs text-muted">{d.so_number} · {fmt(d.quantity)}</span>
                {d.shipment_status === "DELIVERED"
                  ? <Pill tone="low">delivered {d.delivered_date}</Pill>
                  : d.shipment_number ? <Pill tone="accent">{d.shipment_number} · {d.shipment_status.toLowerCase()}</Pill>
                    : <Pill>{d.order_status.toLowerCase()}</Pill>}
              </div>
            ))}
          </div>
        ) : <div className="text-sm text-muted">Not sent to any customer yet.</div>}
      </Stage>
    </div>
  );
}

function Stage({ icon: Icon, label, children }) {
  return (
    <div className="rounded-3xl bg-panel p-4 shadow-card ring-1 ring-line/60">
      <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-muted">
        <span className="grid size-7 place-items-center rounded-lg bg-chrome text-chrome-ink"><Icon className="size-3.5" /></span>{label}
      </div>
      {children}
    </div>
  );
}

function Arrow() {
  return <div className="hidden items-center text-muted lg:flex"><ArrowRight className="size-5" /></div>;
}
