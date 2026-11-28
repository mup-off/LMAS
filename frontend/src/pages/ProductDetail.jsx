import { ArrowLeft } from "lucide-react";
import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, apiAll } from "../api";
import { ErrorNote, Loading, PageHeader, Panel, RISK_STYLES, RiskBadge, Table, cx, fmt } from "../components/ui";
import { useApi } from "../useApi";

function addDays(iso, n) {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}

export default function ProductDetail() {
  const { id } = useParams();
  const { data, error, loading } = useApi(async () => {
    const [overview, history, policies, stock] = await Promise.all([
      api("ai/overview/"),
      apiAll("ai/demand-history/", { product: id }),
      api("ai/reorder-policies/", { params: { product: id, page_size: 1 } }),
      api("inventory/stock/", { params: { product: id } }),
    ]);
    return { row: overview.find((r) => String(r.id) === id), history, policy: policies.results[0], stock };
  }, [id]);

  const chart = useMemo(() => {
    if (!data?.history?.length) return [];
    const points = data.history.map((h) => ({ date: h.date, actual: h.quantity, promo: h.promotion_flag }));
    const r = data.row;
    if (r?.predicted_demand_7d != null) {
      const last = points[points.length - 1];
      last.forecast = last.actual; // join the lines
      last.band = [last.actual, last.actual];
      for (let i = 1; i <= 7; i++) {
        points.push({
          date: addDays(r.forecast_date, i),
          forecast: r.predicted_demand_7d / 7,
          band: [r.p10_7d / 7, r.p90_7d / 7],
        });
      }
    }
    return points;
  }, [data]);

  if (loading) return <Loading />;
  if (error) return <ErrorNote error={error} />;
  const r = data.row;
  if (!r) return <ErrorNote error="Product not found." />;
  const p = data.policy;

  return (
    <>
      <Link to="/" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 transition-colors hover:text-ink">
        <ArrowLeft className="size-3.5" /> Dashboard
      </Link>
      <PageHeader code={`${r.sku} · ${r.category} · Class ${r.abc_class}`} title={r.name}
                  actions={<div className="scale-125 origin-right"><RiskBadge risk={r.risk_class} /></div>} />

      <div className="grid gap-6 lg:grid-cols-3">
        <Panel code="M1" title="Demand: history and 7-day forecast" className="lg:col-span-2">
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chart} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                <CartesianGrid vertical={false} stroke="var(--color-line)" strokeDasharray="4 4" />
                <XAxis dataKey="date" tick={{ fontSize: 10, fontFamily: "JetBrains Mono", fill: "var(--color-muted)" }} tickLine={false}
                       minTickGap={40} axisLine={{ stroke: "var(--color-ink)" }} tickFormatter={(d) => d.slice(5)} />
                <YAxis tick={{ fontSize: 11, fontFamily: "JetBrains Mono", fill: "var(--color-muted)" }} tickLine={false} axisLine={false} />
                <Tooltip content={<DemandTooltip />} />
                {r.forecast_date && <ReferenceLine x={r.forecast_date} stroke="var(--color-ink)" strokeDasharray="3 3"
                  label={{ value: "Today", position: "insideTopRight", fontSize: 10, fontFamily: "JetBrains Mono", fill: "var(--color-ink)" }} />}
                <Area dataKey="band" stroke="none" fill="var(--color-accent)" fillOpacity={0.2} isAnimationActive={false} />
                <Line dataKey="actual" stroke="var(--color-ink)" strokeWidth={1.5} dot={false} isAnimationActive={false} />
                <Line dataKey="forecast" stroke="var(--color-accent)" strokeWidth={2.5} dot={false} strokeDasharray="5 3" />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-3 flex flex-wrap gap-4 text-xs text-muted">
            <span className="flex items-center gap-1"><span className="h-1 w-4 rounded-full bg-ink" />Actual daily demand</span>
            <span className="flex items-center gap-1"><span className="h-1 w-4 rounded-full bg-accent" />Forecast (daily average)</span>
            <span className="flex items-center gap-1"><span className="h-2.5 w-4 rounded bg-accent/20" />P10–P90 range</span>
          </div>
        </Panel>

        <Panel code="M3" title="Stockout risk">
          <RiskBars probabilities={r.risk_probabilities} />
          <dl className="mt-5 grid grid-cols-2 gap-y-2 text-sm">
            <Dt>On hand</Dt><Dd>{fmt(r.stock_on_hand)}</Dd>
            <Dt>Days of cover</Dt><Dd>{fmt(r.days_of_cover, 1)}</Dd>
            <Dt>Below reorder point</Dt><Dd className={r.below_reorder_point ? "text-high" : ""}>{r.below_reorder_point ? "Yes" : "No"}</Dd>
            <Dt>Below safety stock</Dt><Dd className={r.below_safety_stock ? "text-high" : ""}>{r.below_safety_stock ? "Yes" : "No"}</Dd>
          </dl>
        </Panel>

        <Panel code="M1" title="Forecast">
          <Big value={fmt(r.predicted_demand_7d)} unit="units / 7 days" />
          <dl className="mt-4 grid grid-cols-2 gap-y-2 text-sm">
            <Dt>P10 – P90</Dt><Dd>{fmt(r.p10_7d)} – {fmt(r.p90_7d)}</Dd>
            <Dt>Daily average</Dt><Dd>{fmt(r.predicted_demand_7d / 7, 1)}</Dd>
            <Dt>Forecast date</Dt><Dd>{r.forecast_date}</Dd>
          </dl>
        </Panel>

        <Panel code="M2" title={`Lead time · ${r.supplier || "—"}`}>
          <Big value={fmt(r.predicted_lead_time_days, 1)} unit="days predicted" />
          <dl className="mt-4 grid grid-cols-2 gap-y-2 text-sm">
            <Dt>Promised</Dt><Dd>{fmt(r.promised_lead_time_days)} days</Dd>
            <Dt>P90</Dt><Dd>{fmt(r.p90_lead_time_days, 1)} days</Dd>
          </dl>
        </Panel>

        <Panel code="§5.3" title="Reorder policy">
          <Big value={fmt(r.reorder_point)} unit="reorder point" />
          <dl className="mt-4 grid grid-cols-2 gap-y-2 text-sm">
            <Dt>Safety stock</Dt><Dd>{fmt(r.safety_stock)}</Dd>
            <Dt>Order quantity</Dt><Dd>{fmt(r.order_quantity)}</Dd>
            {p && <><Dt>Service z</Dt><Dd>{p.service_level_z}</Dd>
              <Dt>σ demand / day</Dt><Dd>{fmt(p.demand_std, 2)}</Dd>
              <Dt>σ lead time</Dt><Dd>{fmt(p.lead_time_std, 2)} d</Dd></>}
          </dl>
        </Panel>

        <Panel title="Stock by location" className="lg:col-span-3">
          <Table rows={data.stock.map((s, i) => ({ ...s, id: i }))} empty="No stock."
            columns={[
              { key: "warehouse_code", label: "Warehouse" },
              { key: "location_code", label: "Location", className: "font-mono" },
              { key: "lot_number", label: "Lot", render: (s) => s.lot_number
                ? <Link className="font-mono font-semibold text-accent hover:underline" to={`/trace/${s.lot_number}`}>{s.lot_number}</Link>
                : "—" },
              { key: "expiry_date", label: "Expiry", render: (s) => s.expiry_date || "—" },
              { key: "quantity", label: "Quantity", align: "right", render: (s) => fmt(s.quantity) },
            ]} />
        </Panel>
      </div>
    </>
  );
}

const Dt = ({ children }) => <dt className="text-muted">{children}</dt>;
const Dd = ({ children, className }) => <dd className={cx("text-right font-mono tabular", className)}>{children}</dd>;
const Big = ({ value, unit }) => (
  <div>
    <div className="font-display text-5xl leading-none font-bold tracking-tight tabular">{value}</div>
    <div className="mt-1 text-sm text-muted">{unit}</div>
  </div>
);

function RiskBars({ probabilities }) {
  if (!probabilities) return <div className="text-sm text-muted">Not assessed yet.</div>;
  return (
    <div className="space-y-2">
      {["High", "Medium", "Low"].map((k) => (
        <div key={k}>
          <div className="mb-0.5 flex justify-between font-mono text-xs">
            <span className={RISK_STYLES[k].text}>{k}</span>
            <span>{fmt((probabilities[k] || 0) * 100, 1)}%</span>
          </div>
          <div className="h-2.5 overflow-hidden rounded-full bg-line">
            <div className="h-full rounded-full transition-all duration-700"
                 style={{ width: `${(probabilities[k] || 0) * 100}%`, background: RISK_STYLES[k].hex }} />
          </div>
        </div>
      ))}
    </div>
  );
}

function DemandTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-2xl bg-chrome px-4 py-3 font-mono text-xs text-chrome-ink shadow-lift">
      <div className="mb-1 font-semibold">{label}</div>
      {d.actual != null && <div>Actual: {fmt(d.actual)}{d.promo ? " · promo" : ""}</div>}
      {d.forecast != null && d.actual == null && (
        <>
          <div className="text-accent">Forecast: {fmt(d.forecast, 1)} / day</div>
          <div>Range: {fmt(d.band[0], 1)} – {fmt(d.band[1], 1)}</div>
        </>
      )}
    </div>
  );
}
