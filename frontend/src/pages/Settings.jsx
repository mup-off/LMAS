import { Save } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { Button, ErrorNote, Field, Loading, PageHeader, Panel, cx, inputClass } from "../components/ui";
import { useApi } from "../useApi";

const NUMBER_GROUPS = [
  {
    title: "Service level per ABC class", code: "§5.3",
    note: "Safety factor z used in the safety stock formula. Higher z = more safety stock, fewer stockouts.",
    fields: [
      ["z_class_a", "Class A z", "98% service level ≈ 2.05", 0.01],
      ["z_class_b", "Class B z", "95% ≈ 1.65", 0.01],
      ["z_class_c", "Class C z", "90% ≈ 1.28", 0.01],
    ],
  },
  {
    title: "Costs", code: "EOQ",
    note: "Used when a product has no ordering or holding cost of its own.",
    fields: [
      ["default_ordering_cost", "Ordering cost per order", "S in the EOQ formula", 0.01],
      ["holding_cost_rate", "Holding cost rate per year", "Share of unit cost, e.g. 0.25 = 25%", 0.01],
    ],
  },
  {
    title: "Alert thresholds", code: "§5.5",
    fields: [
      ["overstock_days", "Overstock above (days of cover)", "Warning: pause reordering", 1],
      ["expiry_warning_days", "Expiry warning (days)", "Advisory for lots expiring within", 1],
      ["escalation_hours", "Escalate Warning after (hours)", "Unacknowledged Warning becomes Critical", 1],
      ["adjustment_approval_threshold", "Adjustment approval above (units)", "Larger adjustments need a Manager", 1],
    ],
  },
];

export default function Settings() {
  const { data, error, loading } = useApi(() => api("system/settings/"));
  const [form, setForm] = useState(null);
  const [saveError, setSaveError] = useState(null);
  const [saved, setSaved] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => { if (data) setForm(data); }, [data]);
  if (loading || !form) return <><PageHeader code="Administration" title="System settings" /><ErrorNote error={error} /><Loading /></>;

  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setSaved(null); };

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    setSaveError(null);
    try {
      const body = Object.fromEntries(Object.entries(form).filter(([k]) => !["updated_at", "updated_by", "updated_by_username"].includes(k)));
      const result = await api("system/settings/", { method: "PUT", body });
      setForm(result);
      setSaved(new Date());
    } catch (err) {
      setSaveError(err);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save}>
      <PageHeader code="Administration" title="System settings"
        subtitle="Parameters used by the reorder-point calculation and the alert engine. Every change is recorded in the audit log."
        actions={<Button variant="accent" disabled={saving}><Save className="size-4" />{saving ? "Saving…" : "Save settings"}</Button>} />
      <ErrorNote error={saveError} />
      {saved && <div className="mb-4 rounded-2xl bg-low-soft px-4 py-3 text-sm font-medium text-low">Settings saved.</div>}

      <div className="grid gap-5 lg:grid-cols-2">
        {NUMBER_GROUPS.map((g, i) => (
          <Panel key={g.title} code={g.code} title={g.title} style={{ animationDelay: `${i * 60}ms` }}>
            {g.note && <p className="mb-4 text-sm text-muted">{g.note}</p>}
            <div className="grid gap-4 sm:grid-cols-2">
              {g.fields.map(([key, label, hint, step]) => (
                <Field key={key} label={label} hint={hint}>
                  <input className={cx(inputClass, "font-mono")} type="number" step={step} min="0" required
                         value={form[key]} onChange={(e) => set(key, e.target.value)} />
                </Field>
              ))}
            </div>
          </Panel>
        ))}

        <Panel code="§5.5" title="Critical alert notifications" style={{ animationDelay: "180ms" }}>
          <p className="mb-4 text-sm text-muted">Channels used to reach Managers when a Critical alert is raised (sending is added with the alert engine).</p>
          <div className="space-y-3">
            {[["notify_critical_email", "Email", "Sent to each Manager's email address"],
              ["notify_critical_sms", "SMS", "Sent to each Manager's phone number"]].map(([key, label, hint]) => (
              <label key={key} className="flex cursor-pointer items-center justify-between gap-4 rounded-2xl p-3 ring-1 ring-line">
                <span><span className="block text-sm font-semibold">{label}</span><span className="block text-xs text-muted">{hint}</span></span>
                <Toggle checked={form[key]} onChange={(v) => set(key, v)} />
              </label>
            ))}
          </div>
          <div className="mt-5 text-xs text-muted">
            Last changed {form.updated_at ? new Date(form.updated_at).toLocaleString() : "never"}
            {form.updated_by_username && ` by ${form.updated_by_username}`}.
          </div>
        </Panel>
      </div>
    </form>
  );
}

function Toggle({ checked, onChange }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)}
            className={cx("relative h-7 w-12 shrink-0 rounded-full transition-colors", checked ? "bg-accent" : "bg-line")}>
      <span className={cx("absolute top-1 left-1 size-5 rounded-full bg-white shadow-card transition-transform",
                          checked && "translate-x-5")} />
    </button>
  );
}
