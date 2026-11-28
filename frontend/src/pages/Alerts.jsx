import { Check, CheckCheck } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, Empty, ErrorNote, Loading, PageHeader, Panel, cx } from "../components/ui";
import { useApi } from "../useApi";

const TIER_STYLE = {
  CRITICAL: "border-l-high bg-panel",
  WARNING: "border-l-medium bg-panel",
  ADVISORY: "border-l-accent bg-panel",
};

export default function Alerts() {
  const { can } = useAuth();
  const [tier, setTier] = useState("");
  const [status, setStatus] = useState("OPEN");
  const { data, error, loading, reload } = useApi(
    () => api("alerts/", { params: { tier, status } }), [tier, status]);

  async function act(alert, action) {
    await api(`alerts/${alert.id}/${action}/`, { method: "POST" });
    reload();
  }

  return (
    <>
      <PageHeader code="Decision engine" title="Alerts"
                  subtitle={can("MANAGER")
                    ? "Critical, Warning and Advisory alerts with recommended actions, highest priority first."
                    : "Alerts for your area of work. Acknowledge them once you have seen them; a Manager resolves them."} />
      <div className="mb-4 flex flex-wrap gap-2">
        {["", "CRITICAL", "WARNING", "ADVISORY"].map((t) => (
          <Chip key={t} active={tier === t} onClick={() => setTier(t)}>{t || "All tiers"}</Chip>
        ))}
        <span className="mx-1 w-px self-stretch bg-line" />
        {["OPEN", "ACKNOWLEDGED", "RESOLVED"].map((s) => (
          <Chip key={s} active={status === s} onClick={() => setStatus(s)}>{s}</Chip>
        ))}
      </div>
      <ErrorNote error={error} />
      {loading ? <Loading /> : data?.results?.length ? (
        <div className="space-y-2">
          {data.results.map((a, i) => (
            <div key={a.id} style={{ animationDelay: `${i * 40}ms` }}
                 className={cx("rise flex flex-wrap items-start gap-4 rounded-2xl border-l-[6px] p-4 shadow-card ring-1 ring-line/60", TIER_STYLE[a.tier])}>
              <div className="flex-1">
                <div className="text-xs font-semibold text-muted">
                  {a.tier} · {a.kind.replaceAll("_", " ")} {a.product_sku && `· ${a.product_sku}`}
                </div>
                <div className="mt-1 font-medium">{a.message}</div>
                {a.recommended_action && <div className="mt-1 text-sm">→ {a.recommended_action}</div>}
              </div>
              <div className="flex gap-2">
                {a.status === "OPEN" && <Button variant="ghost" onClick={() => act(a, "acknowledge")}><Check className="size-4" />Acknowledge</Button>}
                {a.status !== "RESOLVED" && can("MANAGER") && <Button onClick={() => act(a, "resolve")}><CheckCheck className="size-4" />Resolve</Button>}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <Panel>
          <Empty>
            No alerts here. Alerts will be raised automatically by the decision engine
            (Phase 5); until then, see High-risk products on the dashboard.
          </Empty>
        </Panel>
      )}
    </>
  );
}

function Chip({ active, children, ...props }) {
  return (
    <button {...props}
            className={cx("rounded-full px-3.5 py-1.5 text-xs font-semibold capitalize transition-all",
                          active ? "bg-strong text-strong-ink shadow-card" : "bg-panel text-muted ring-1 ring-line hover:text-ink")}>
      {children}
    </button>
  );
}
