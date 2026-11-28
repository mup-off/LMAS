import { AlertTriangle, Bell, Boxes, PackageSearch, Play, ShoppingCart } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Bar, CartesianGrid, Cell, ComposedChart, Pie, PieChart, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis,
} from "recharts";
import { api } from "../api";
import { useAuth } from "../auth";
import {
  Button, ErrorNote, Loading, PageHeader, Panel, RISK_STYLES, RiskBadge, Segmented, Stat, Table, cx, fmt,
} from "../components/ui";
import { useApi } from "../useApi";
import { useLiveReload } from "../live";

const RISK_ORDER = { High: 0, Medium: 1, Low: 2 };
const AXIS_TICK = { fontSize: 11, fontFamily: "JetBrains Mono", fill: "var(--color-muted)" };

export default function Dashboard() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const overview = useApi(() => api("ai/overview/"));
  const alerts = useApi(() => api("alerts/summary/"));
  useLiveReload(overview.reload, 800);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState(null);
  const [filter, setFilter] = useState("all");

  const rows = overview.data || [];
  const stats = useMemo(() => {
    const count = (risk) => rows.filter((r) => r.risk_class === risk).length;
    return {
      units: rows.reduce((s, r) => s + r.stock_on_hand, 0),
      belowRop: rows.filter((r) => r.below_reorder_point).length,
      high: count("High"), medium: count("Medium"), low: count("Low"),
      asOf: rows.find((r) => r.forecast_date)?.forecast_date,
    };
  }, [rows]);

  const priority = useMemo(() => {
    const filtered = rows.filter((r) =>
      filter === "all" ? true : filter === "reorder" ? r.below_reorder_point : r.risk_class === "High");
    return filtered.sort((a, b) =>
      (RISK_ORDER[a.risk_class] ?? 3) - (RISK_ORDER[b.risk_class] ?? 3) ||
      (a.days_of_cover ?? 1e9) - (b.days_of_cover ?? 1e9));
  }, [rows, filter]);

  async function runAssessment() {
    setRunning(true);
    setRunError(null);
    try {
      await api("ai/assess/", { method: "POST", body: {} });
      overview.reload();
    } catch (e) {
      setRunError(e);
    } finally {
      setRunning(false);
    }
  }

  const n = rows.length || 1;
  const openAlerts = alerts.data ? alerts.data.CRITICAL + alerts.data.WARNING + alerts.data.ADVISORY : null;

  return (
    <>
      <PageHeader
        code={stats.asOf ? `Data as of ${stats.asOf}` : "Inventory overview"}
        title="Inventory dashboard"
        subtitle="Stock levels with the latest demand forecast, lead-time estimate, reorder policy and stockout risk for every product."
        actions={can("ADMIN", "MANAGER") && (
          <Button variant="accent" onClick={runAssessment} disabled={running}>
            <Play className={cx("size-4", running && "animate-spin")} /> {running ? "Running models…" : "Run AI assessment"}
          </Button>
        )}
      />
      <ErrorNote error={runError || overview.error} />

      {overview.loading && !overview.data ? <Loading /> : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
            <Stat label="Products" value={rows.length} icon={PackageSearch} delay={0} note="active SKUs" />
            <Stat label="Units on hand" value={fmt(stats.units)} icon={Boxes} delay={60} note="across all locations" />
            <Stat label="At or below reorder point" value={stats.belowRop} tone="accent" icon={ShoppingCart}
                  delay={120} meter={stats.belowRop / n} note={`${Math.round((stats.belowRop / n) * 100)}% of products`} />
            <Stat label="High risk" value={stats.high} tone="high" icon={AlertTriangle} delay={180}
                  meter={stats.high / n} note="stockout likely" />
            <Stat label="Open alerts" value={openAlerts ?? "—"} tone="medium" icon={Bell} delay={240}
                  note={alerts.data ? `${alerts.data.CRITICAL} critical` : null} />
          </div>

          <div className="grid gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
            <Panel code="M3" title="Stockout risk mix" style={{ animationDelay: "80ms" }}>
              <RiskRing high={stats.high} medium={stats.medium} low={stats.low} />
            </Panel>
            <Panel code="M1·M2" title="Stock vs reorder point" style={{ animationDelay: "140ms" }} actions={<Legend />}>
              <StockChart rows={rows} onSelect={(id) => navigate(`/products/${id}`)} />
            </Panel>
          </div>

          <Panel code="M3" title="Priority list" style={{ animationDelay: "200ms" }}
                 actions={<Segmented value={filter} onChange={setFilter}
                                     options={[["all", "All"], ["reorder", "Needs order"], ["high", "High risk"]]} />}>
            <Table
              rows={priority}
              onRowClick={(r) => navigate(`/products/${r.id}`)}
              empty={rows.length ? "Nothing matches this filter." : "No products yet. Load demo data with: python manage.py seed_demo"}
              columns={[
                { key: "sku", label: "Product", render: (r) => (
                  <div className="pl-1.5">
                    <div className="font-mono text-[13px] font-semibold">{r.sku}</div>
                    <div className="text-xs text-muted">{r.name} · {r.category} · class {r.abc_class}</div>
                  </div>
                ) },
                { key: "risk_class", label: "Risk", render: (r) => <RiskBadge risk={r.risk_class} /> },
                { key: "stock_on_hand", label: "On hand", align: "right", render: (r) => (
                  <span className={cx(r.below_safety_stock && "font-semibold text-high")}>{fmt(r.stock_on_hand)}</span>
                ) },
                { key: "inventory_position", label: "Position", align: "right", render: (r) => (
                  <span title={`On hand ${r.stock_on_hand} + on order ${r.on_order} − reserved ${r.reserved}`}>
                    {fmt(r.inventory_position)}
                    {(r.on_order > 0 || r.reserved > 0) && (
                      <span className="block text-[10px] text-muted">
                        {r.on_order > 0 && `+${fmt(r.on_order)} PO`}{r.on_order > 0 && r.reserved > 0 && " "}{r.reserved > 0 && `−${fmt(r.reserved)} SO`}
                      </span>
                    )}
                  </span>
                ) },
                { key: "safety_stock", label: "Safety stock", align: "right", render: (r) => fmt(r.safety_stock) },
                { key: "reorder_point", label: "Reorder point", align: "right", render: (r) => fmt(r.reorder_point) },
                { key: "days_of_cover", label: "Cover", align: "right", render: (r) => <CoverBar days={r.days_of_cover} /> },
                { key: "predicted_demand_7d", label: "Demand 7d", align: "right", render: (r) => fmt(r.predicted_demand_7d) },
                { key: "lead", label: "Lead time (P90)", align: "right", render: (r) =>
                  r.predicted_lead_time_days == null ? "—" : `${fmt(r.predicted_lead_time_days, 1)}d (${fmt(r.p90_lead_time_days, 1)})` },
                { key: "order", label: "Suggested order", align: "right", render: (r) =>
                  r.below_reorder_point
                    ? <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-0.5 font-sans text-xs font-semibold text-accent">
                        <ShoppingCart className="size-3" />{fmt(r.order_quantity)} · {r.supplier}
                      </span>
                    : <span className="text-muted">—</span> },
              ]}
            />
          </Panel>
        </div>
      )}
    </>
  );
}

/** Days of cover with a small bar (full at 30 days). */
function CoverBar({ days }) {
  if (days == null) return "—";
  const tone = days < 7 ? "bg-high" : days < 14 ? "bg-medium" : "bg-low";
  return (
    <div className="flex items-center justify-end gap-2">
      <span>{fmt(days, 1)}d</span>
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-line">
        <span className={cx("block h-full rounded-full", tone)} style={{ width: `${Math.min(100, (days / 30) * 100)}%` }} />
      </span>
    </div>
  );
}

function RiskRing({ high, medium, low }) {
  const total = high + medium + low;
  if (!total) return <div className="py-10 text-center text-sm text-muted">Run the AI assessment to classify products.</div>;
  const data = [
    { name: "High", value: high }, { name: "Medium", value: medium }, { name: "Low", value: low },
  ].filter((d) => d.value > 0);
  return (
    <div>
      <div className="relative mx-auto h-52 w-52">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="value" innerRadius="70%" outerRadius="100%" paddingAngle={3}
                 cornerRadius={8} stroke="none" startAngle={90} endAngle={-270}>
              {data.map((d) => <Cell key={d.name} fill={RISK_STYLES[d.name].hex} />)}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div>
            <div className="font-display text-4xl leading-none font-bold">{high}</div>
            <div className="mt-1 text-xs font-medium text-muted">high risk of {total}</div>
          </div>
        </div>
      </div>
      <div className="mt-5 space-y-2">
        {[["High", high], ["Medium", medium], ["Low", low]].map(([k, v]) => (
          <div key={k} className="flex items-center gap-3 text-sm">
            <span className={cx("size-2.5 rounded-full", RISK_STYLES[k].dot)} />
            <span className="flex-1">{k}</span>
            <span className="font-mono text-[13px] font-semibold">{v}</span>
            <span className="w-10 text-right font-mono text-xs text-muted">{Math.round((v / total) * 100)}%</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function Legend() {
  return (
    <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
      {Object.entries(RISK_STYLES).map(([k, s]) => (
        <span key={k} className="flex items-center gap-1.5"><span className={cx("size-2.5 rounded-full", s.dot)} />{k}</span>
      ))}
      <span className="flex items-center gap-1.5"><span className="h-1 w-4 rounded-full bg-ink" />Reorder point</span>
    </div>
  );
}

function StockChart({ rows, onSelect }) {
  const data = rows.map((r) => ({ ...r, label: r.sku.replace("SKU-", "") }));
  return (
    <div className="h-80">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -12 }}>
          <CartesianGrid vertical={false} stroke="var(--color-line)" strokeDasharray="4 4" />
          <XAxis dataKey="label" tick={AXIS_TICK} interval={0} tickLine={false} axisLine={false} />
          <YAxis tick={AXIS_TICK} tickLine={false} axisLine={false} />
          <Tooltip content={<StockTooltip />} cursor={{ fill: "var(--color-accent)", fillOpacity: 0.08, radius: 8 }} />
          <Bar dataKey="stock_on_hand" maxBarSize={20} radius={[6, 6, 2, 2]}
               onClick={(d) => onSelect(d.id ?? d.payload?.id)} className="cursor-pointer">
            {data.map((r) => <Cell key={r.id} fill={RISK_STYLES[r.risk_class]?.hex || "var(--color-muted)"} />)}
          </Bar>
          <Scatter dataKey="reorder_point" isAnimationActive={false}
                   shape={({ cx: x, cy: y }) => <rect x={x - 11} y={y - 2} width={22} height={4} rx={2} fill="var(--color-ink)" />} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function StockTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <div className="rounded-2xl bg-chrome px-4 py-3 text-xs text-chrome-ink shadow-lift">
      <div className="mb-2 flex items-center gap-2">
        <span className="font-mono font-semibold">{r.sku}</span>
        <RiskBadge risk={r.risk_class} />
      </div>
      <div className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5 font-mono">
        <span className="text-chrome-ink/60">On hand</span><span className="text-right">{fmt(r.stock_on_hand)}</span>
        <span className="text-chrome-ink/60">Reorder point</span><span className="text-right">{fmt(r.reorder_point)}</span>
        <span className="text-chrome-ink/60">Safety stock</span><span className="text-right">{fmt(r.safety_stock)}</span>
      </div>
    </div>
  );
}
