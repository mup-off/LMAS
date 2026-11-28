import { useState } from "react";
import { api } from "../api";
import { Button, ErrorNote, Loading, PageHeader, Panel, Table, cx, inputClass } from "../components/ui";
import { useApi } from "../useApi";

const ACTIONS = ["", "LOGIN", "CREATE", "UPDATE", "DELETE", "DEACTIVATE", "APPROVE", "REJECT", "RUN"];
const ACTION_STYLE = {
  LOGIN: "bg-field text-muted ring-1 ring-line", CREATE: "bg-low-soft text-low", UPDATE: "bg-accent-soft text-accent",
  DELETE: "bg-high-soft text-high", DEACTIVATE: "bg-high-soft text-high", APPROVE: "bg-low-soft text-low",
  REJECT: "bg-medium-soft text-medium", RUN: "bg-chrome text-chrome-ink",
};

export default function AuditLog() {
  const [action, setAction] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading } = useApi(
    () => api("system/audit-logs/", { params: { action, search, page } }), [action, search, page]);
  const pages = Math.max(1, Math.ceil((data?.count || 0) / 50));

  return (
    <>
      <PageHeader code="Administration" title="Audit log"
                  subtitle="Every sign-in, change to master data, users and settings, approval and AI run, with who did it and when." />
      <Panel actions={
        <div className="flex flex-wrap gap-2">
          <input className={cx(inputClass, "w-56 py-1.5")} placeholder="Search object or user…" value={search}
                 onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          <select className={cx(inputClass, "w-auto py-1.5")} value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }}>
            {ACTIONS.map((a) => <option key={a} value={a}>{a ? a.charAt(0) + a.slice(1).toLowerCase() : "All actions"}</option>)}
          </select>
        </div>
      } title="Activity">
        <ErrorNote error={error} />
        {loading ? <Loading /> : (
          <>
            <Table rows={data?.results} empty="Nothing recorded yet."
              columns={[
                { key: "created_at", label: "When", className: "font-mono text-xs whitespace-nowrap",
                  render: (l) => new Date(l.created_at).toLocaleString() },
                { key: "username", label: "User", render: (l) => l.username || "—" },
                { key: "action", label: "Action", render: (l) => (
                  <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold", ACTION_STYLE[l.action])}>
                    {l.action.charAt(0) + l.action.slice(1).toLowerCase()}
                  </span>
                ) },
                { key: "object", label: "Object", render: (l) => (
                  <div><div className="text-sm">{l.object_repr || "—"}</div>
                    <div className="font-mono text-[11px] text-muted">{l.object_type}{l.object_id && ` #${l.object_id}`}</div></div>
                ) },
                { key: "changes", label: "Details", render: (l) => <Changes log={l} /> },
                { key: "ip_address", label: "IP", className: "font-mono text-xs text-muted", render: (l) => l.ip_address || "—" },
              ]} />
            {pages > 1 && (
              <div className="mt-4 flex items-center justify-end gap-2 text-sm text-muted">
                <Button variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Prev</Button>
                <span>{page} / {pages}</span>
                <Button variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
              </div>
            )}
          </>
        )}
      </Panel>
    </>
  );
}

function Changes({ log }) {
  const c = log.changes || {};
  if (log.action === "UPDATE") {
    return (
      <div className="space-y-0.5 text-xs">
        {Object.entries(c).slice(0, 4).map(([k, v]) => (
          <div key={k}><span className="font-mono text-muted">{k}</span>{" "}
            <span className="text-high line-through">{String(v?.from ?? "—")}</span> →{" "}
            <span className="font-semibold text-low">{String(v?.to ?? "—")}</span></div>
        ))}
        {Object.keys(c).length > 4 && <div className="text-muted">+{Object.keys(c).length - 4} more</div>}
      </div>
    );
  }
  if (c.note) return <div className="text-xs">{c.note}</div>;
  if (log.action === "RUN") return <div className="text-xs">{c.assessed} assessed, {c.failed} failed</div>;
  return <span className="text-xs text-muted">—</span>;
}
