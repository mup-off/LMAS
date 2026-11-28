import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, ErrorNote, Loading, PageHeader, Panel, Table, cx, fmt } from "../components/ui";
import { useApi } from "../useApi";

const CODE = { DEMAND: "M1", LEAD_TIME: "M2", RISK: "M3", POLICY: "M4" };

export default function Models() {
  const { can } = useAuth();
  const isAdmin = can("ADMIN");
  const { data, error, loading, reload } = useApi(() => api("ai/models/", { params: { page_size: 200 } }));
  const all = data?.results || [];
  const models = all.filter((m) => m.is_active);
  const registered = new Set(models.map((m) => m.kind));

  return (
    <>
      <PageHeader code="Model registry" title="AI models"
                  subtitle="Trained models loaded by the backend, with the features they use and their test results." />
      <ErrorNote error={error} />
      {loading ? <Loading /> : (
        <div className="grid gap-6 xl:grid-cols-2">
          {models.map((m, i) => (
            <Panel key={m.id} code={CODE[m.kind]} title={m.kind_display.split(": ")[1]} style={{ animationDelay: `${i * 80}ms` }}>
              <dl className="grid grid-cols-[140px_1fr] gap-y-1.5 text-sm">
                <dt className="text-muted">Algorithm</dt><dd>{m.algorithm || m.name}</dd>
                <dt className="text-muted">Target</dt><dd className="font-mono text-xs">{m.target}</dd>
                <dt className="text-muted">Registered</dt><dd className="font-mono text-xs">{new Date(m.registered_at).toLocaleString()}</dd>
                <dt className="text-muted">Data</dt><dd>{m.metadata.dataset_type || m.metadata.data_type || "—"}</dd>
              </dl>
              <div className="mt-5 mb-1.5 text-[13px] font-semibold text-muted">Features</div>
              <div className="mt-1 flex flex-wrap gap-1">
                {m.features.map((f) => <span key={f} className="rounded-full bg-accent-soft px-2.5 py-0.5 font-mono text-[11px] text-accent">{f}</span>)}
              </div>
              <div className="mt-5 mb-1.5 text-[13px] font-semibold text-muted">Test results</div>
              <Metrics model={m} />
            </Panel>
          ))}
          {isAdmin && <Versions versions={all} onChange={reload} />}
          {!registered.has("POLICY") && (
            <Panel code="M4" title="Inventory policy comparison">
              <div className="text-sm text-muted">
                Not added yet. Model 4 compares the fixed reorder policy with the dynamic AI policy by simulation
                (plan Section 5.6). Its results will appear here once added to <span className="font-mono">ai_models/</span>.
              </div>
            </Panel>
          )}
        </div>
      )}
    </>
  );
}

function Metrics({ model }) {
  const md = model.metadata;
  if (model.kind === "DEMAND") {
    const rows = [
      { id: 1, name: md.model_name, mae: md.mae, rmse: md.rmse, wape: md.wape_percent },
      { id: 2, name: "Naive baseline", mae: md.baseline_mae, rmse: md.baseline_rmse, wape: md.baseline_wape_percent },
    ];
    return <Table rows={rows} columns={[
      { key: "name", label: "Model" },
      { key: "mae", label: "MAE", align: "right", render: (r) => fmt(r.mae, 1) },
      { key: "rmse", label: "RMSE", align: "right", render: (r) => fmt(r.rmse, 1) },
      { key: "wape", label: "WAPE %", align: "right", render: (r) => fmt(r.wape, 1) },
    ]} />;
  }
  if (model.kind === "LEAD_TIME" && Array.isArray(md.metrics)) {
    return <Table rows={md.metrics.map((r, i) => ({ ...r, id: i }))} columns={[
      { key: "Model", label: "Model" },
      { key: "MAE_days", label: "MAE (days)", align: "right", render: (r) => fmt(r.MAE_days, 2) },
      { key: "RMSE_days", label: "RMSE (days)", align: "right", render: (r) => fmt(r.RMSE_days, 2) },
      { key: "R2", label: "R²", align: "right", render: (r) => fmt(r.R2, 2) },
    ]} />;
  }
  if (model.kind === "RISK") {
    const rows = [
      ["Validation accuracy", md.validation_accuracy], ["High-risk precision", md.high_risk_precision],
      ["High-risk recall", md.high_risk_recall], ["High-risk F1", md.high_risk_f1],
    ].map(([name, v], i) => ({ id: i, name, v }));
    return (
      <>
        <Table rows={rows} columns={[
          { key: "name", label: "Metric" },
          { key: "v", label: "Value", align: "right", render: (r) => fmt(r.v, 3) },
        ]} />
        {md.limitations && <ul className="mt-3 list-disc pl-5 text-xs text-muted">
          {md.limitations.map((l) => <li key={l}>{l}</li>)}
        </ul>}
      </>
    );
  }
  return <pre className="overflow-x-auto text-xs">{JSON.stringify(md, null, 2)}</pre>;
}

/** Admin: every registered version, with a switch to make an older or newer one active. */
function Versions({ versions, onChange }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  async function activate(m) {
    setBusy(m.id);
    setError(null);
    try {
      await api(`ai/models/${m.id}/activate/`, { method: "POST" });
      onChange();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }
  return (
    <Panel title="Model versions" className="xl:col-span-2">
      <p className="mb-3 text-sm text-muted">
        New model files are registered with <span className="font-mono">python manage.py register_models</span>.
        Earlier versions are kept so you can switch back.
      </p>
      <ErrorNote error={error} />
      <Table rows={versions} columns={[
        { key: "kind", label: "Model", render: (m) => <span className="font-semibold">{CODE[m.kind]} · {m.kind_display.split(": ")[1]}</span> },
        { key: "file_path", label: "File", className: "font-mono text-xs" },
        { key: "file_sha256", label: "Checksum", className: "font-mono text-xs text-muted", render: (m) => m.file_sha256.slice(0, 12) },
        { key: "registered_at", label: "Registered", className: "text-xs", render: (m) => new Date(m.registered_at).toLocaleString() },
        { key: "is_active", label: "Status", render: (m) => (
          <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold",
                              m.is_active ? "bg-low-soft text-low" : "bg-field text-muted ring-1 ring-line")}>
            {m.is_active ? "Active" : "Inactive"}
          </span>
        ) },
        { key: "action", label: "", render: (m) => !m.is_active && (
          <Button variant="ghost" className="px-3 py-1.5" disabled={busy === m.id} onClick={() => activate(m)}>Make active</Button>
        ) },
      ]} />
    </Panel>
  );
}
