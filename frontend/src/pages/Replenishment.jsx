import { Check, PackagePlus, RefreshCw, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, Empty, ErrorNote, Loading, PageHeader, Panel, Pill, RiskBadge, Segmented, cx, fmt, inputClass } from "../components/ui";
import { useApi } from "../useApi";

const STATUS_TONE = { PROPOSED: "medium", APPROVED: "accent", REJECTED: "muted", ORDERED: "low" };

/**
 * AI replenishment recommendations.
 * Logistics Manager: refresh, approve (quantity editable) or reject.
 * Procurement Officer: select approved ones and create purchase orders (one per supplier).
 */
export default function Replenishment() {
  const { can } = useAuth();
  const isManager = can("MANAGER");
  const isBuyer = can("PROCUREMENT");
  const [status, setStatus] = useState(isManager ? "PROPOSED" : "APPROVED");
  const list = useApi(() => api("replenishment/recommendations/", { params: { status, page_size: 200 } }), [status]);
  const [selected, setSelected] = useState(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);

  const rows = list.data?.results || [];

  async function refresh() {
    setBusy(true); setError(null); setMessage(null);
    try {
      const r = await api("replenishment/recommendations/generate/", { method: "POST" });
      setMessage({ text: r.created ? `${r.created} new recommendation${r.created > 1 ? "s" : ""} proposed.` : "No new recommendations: every product is above its reorder point or already has one." });
      list.reload();
    } catch (e) { setError(e); } finally { setBusy(false); }
  }

  async function createOrders() {
    setBusy(true); setError(null); setMessage(null);
    try {
      const r = await api("replenishment/recommendations/create-orders/", { method: "POST", body: { ids: [...selected] } });
      setMessage({ text: "Draft purchase orders created:", pos: r.purchase_orders });
      setSelected(new Set());
      list.reload();
    } catch (e) { setError(e); } finally { setBusy(false); }
  }

  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <>
      <PageHeader code="AI decision engine" title="Replenishment"
        subtitle={isManager
          ? "Orders the AI proposes from the latest forecast, lead time and risk. Approve them (adjust the quantity if needed) or reject them; Procurement then places the orders."
          : "Reorder recommendations approved by the Logistics Manager. Select them and create purchase orders, one per supplier."}
        actions={<>
          {isManager && <Button variant="ghost" onClick={refresh} disabled={busy}><RefreshCw className={cx("size-4", busy && "animate-spin")} />Refresh from AI</Button>}
          {isBuyer && status === "APPROVED" && (
            <Button variant="accent" onClick={createOrders} disabled={busy || !selected.size}>
              <PackagePlus className="size-4" />Create purchase orders{selected.size ? ` (${selected.size})` : ""}
            </Button>
          )}
        </>} />
      <ErrorNote error={error} />
      {message && (
        <div className="mb-4 rounded-2xl bg-low-soft px-4 py-3 text-sm font-medium text-low ring-1 ring-low/20">
          {message.text}{" "}
          {message.pos?.map((po, i) => (
            <span key={po.id}>{i > 0 && ", "}<Link to={`/purchase-orders/${po.id}`} className="font-mono underline">{po.number}</Link></span>
          ))}
        </div>
      )}

      <div className="rise mb-5 flex flex-wrap items-center gap-3">
        <Segmented value={status} onChange={(v) => { setStatus(v); setSelected(new Set()); }}
                   options={[["PROPOSED", "Proposed"], ["APPROVED", "Approved"], ["ORDERED", "Ordered"], ["REJECTED", "Rejected"], ["", "All"]]} />
        {isBuyer && status === "APPROVED" && rows.length > 0 && (
          <button type="button" className="text-sm font-semibold text-accent hover:underline"
                  onClick={() => setSelected(selected.size === rows.length ? new Set() : new Set(rows.map((r) => r.id)))}>
            {selected.size === rows.length ? "Clear selection" : "Select all"}
          </button>
        )}
      </div>

      {list.loading ? <Loading /> : !rows.length ? (
        <Panel><Empty>
          {status === "PROPOSED" ? "Nothing proposed. Run the AI assessment on the dashboard, or press Refresh from AI." : "Nothing here."}
        </Empty></Panel>
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {rows.map((r, i) => (
            <RecommendationCard key={r.id} rec={r} delay={i * 40} canReview={isManager} canOrder={isBuyer}
                                selected={selected.has(r.id)} onToggle={() => toggle(r.id)} onChange={list.reload} />
          ))}
        </div>
      )}
    </>
  );
}

function RecommendationCard({ rec: r, delay, canReview, canOrder, selected, onToggle, onChange }) {
  const [qty, setQty] = useState(r.suggested_quantity);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function review(action) {
    const note = action === "reject" ? window.prompt("Why reject this recommendation?") : "";
    if (note === null) return;
    setBusy(true); setError(null);
    try {
      await api(`replenishment/recommendations/${r.id}/${action}/`, { method: "POST", body: { quantity: Number(qty), note } });
      onChange();
    } catch (e) { setError(e); setBusy(false); }
  }

  const selectable = canOrder && r.status === "APPROVED";
  return (
    <div onClick={selectable ? onToggle : undefined}
         className={cx("rise rounded-3xl bg-panel p-5 shadow-card ring-1 transition-all",
                       selected ? "ring-2 ring-accent" : "ring-line/60", selectable && "cursor-pointer hover:ring-accent/50")}
         style={{ animationDelay: `${delay}ms` }}>
      <div className="flex items-start gap-3">
        {selectable
          ? <input type="checkbox" checked={selected} onChange={onToggle} onClick={(e) => e.stopPropagation()} className="mt-1.5 size-5 accent-[var(--color-accent)]" />
          : <div className="grid size-10 shrink-0 place-items-center rounded-2xl bg-accent-soft text-accent"><Sparkles className="size-5" /></div>}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-lg font-bold">{r.product_sku}</span>
            <RiskBadge risk={r.risk_class || null} />
            <Pill tone={STATUS_TONE[r.status]}>{r.status.toLowerCase()}</Pill>
          </div>
          <div className="text-sm text-muted">{r.product_name} · from {r.supplier_name} <span className="font-mono text-xs">{r.supplier_code}</span></div>
        </div>
        <div className="text-right">
          <div className="font-display text-3xl leading-none font-bold">{fmt(r.quantity)}</div>
          <div className="text-xs text-muted">{r.approved_quantity && r.approved_quantity !== r.suggested_quantity ? `AI suggested ${fmt(r.suggested_quantity)}` : "units to order"}</div>
        </div>
      </div>

      {/* Inventory position = on hand + on order - reserved, against the reorder point */}
      <div className="mt-4 grid grid-cols-5 gap-1 rounded-2xl bg-field p-3 text-center text-xs">
        {[["On hand", r.stock_on_hand], ["+ On order", r.on_order], ["− Reserved", r.reserved],
          ["= Position", r.inventory_position], ["Reorder pt", Math.round(r.reorder_point)]].map(([label, v], i) => (
          <div key={label} className={cx(i === 3 && "font-semibold", i === 3 && r.inventory_position <= r.reorder_point && "text-high")}>
            <div className="font-mono text-sm tabular">{fmt(v)}</div><div className="text-muted">{label}</div>
          </div>
        ))}
      </div>
      <p className="mt-3 text-sm">{r.reason}</p>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {r.forecast_7d != null && <span>7-day demand <b className="text-ink">{fmt(r.forecast_7d)}</b></span>}
        {r.lead_time_days != null && <span>Lead time <b className="text-ink">{fmt(r.lead_time_days, 1)} d</b></span>}
        <span>Safety stock <b className="text-ink">{fmt(r.safety_stock)}</b></span>
        <span>Proposed {new Date(r.created_at).toLocaleDateString()}</span>
        {r.reviewed_by_username && <span>{r.status === "REJECTED" ? "Rejected" : "Approved"} by {r.reviewed_by_username}{r.review_note && `: ${r.review_note}`}</span>}
        {r.po_number && <span>Ordered on <Link to={`/purchase-orders/${r.purchase_order}`} className="font-mono font-semibold text-accent hover:underline" onClick={(e) => e.stopPropagation()}>{r.po_number}</Link> by {r.ordered_by_username}</span>}
      </div>

      {canReview && r.status === "PROPOSED" && (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
          <label className="flex items-center gap-2 text-sm">
            Quantity
            <input type="number" min="1" className={cx(inputClass, "w-28 py-1.5 font-mono")} value={qty} onChange={(e) => setQty(e.target.value)} />
          </label>
          <Button className="px-3 py-1.5" disabled={busy || !(Number(qty) > 0)} onClick={() => review("approve")}><Check className="size-3.5" />Approve</Button>
          <Button variant="ghost" className="px-3 py-1.5" disabled={busy} onClick={() => review("reject")}><X className="size-3.5" />Reject</Button>
        </div>
      )}
      {error && <div className="mt-2 text-sm text-high">{error.message}</div>}
    </div>
  );
}
