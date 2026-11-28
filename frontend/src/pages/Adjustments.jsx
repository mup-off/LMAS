import { Check, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api, apiAll } from "../api";
import { useAuth } from "../auth";
import {
  Button, ErrorNote, Field, Loading, PageHeader, Panel, Segmented, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

const REASONS = ["CYCLE_COUNT", "DAMAGED", "EXPIRED", "LOST", "FOUND", "OTHER"];
const STATUS_STYLE = {
  PENDING: "bg-medium-soft text-medium",
  APPLIED: "bg-low-soft text-low",
  REJECTED: "bg-high-soft text-high",
};

export default function Adjustments() {
  const { can, user } = useAuth();
  const isManager = can("MANAGER");
  const canRequest = can("STOREKEEPER");
  const settings = useApi(() => api("system/settings/"));
  const [status, setStatus] = useState(isManager ? "PENDING" : "");
  const list = useApi(() => api("inventory/adjustments/", { params: { status } }), [status]);
  const threshold = settings.data?.adjustment_approval_threshold;

  return (
    <>
      <PageHeader code="Stock counts" title="Adjustments"
        subtitle={threshold != null
          ? `Adjustments of up to ${threshold} units are applied at once. Larger ones wait for a Manager's approval.`
          : "Stock count corrections with a reason code."} />

      <div className={cx("grid gap-5", canRequest && "xl:grid-cols-[380px_minmax(0,1fr)]")}>
        {canRequest && <RequestForm onDone={list.reload} />}

        <Panel title={isManager ? "Requests" : "My requests"}
               actions={<Segmented value={status} onChange={setStatus}
                          options={[["PENDING", "Waiting"], ["APPLIED", "Applied"], ["REJECTED", "Rejected"], ["", "All"]]} />}>
          <ErrorNote error={list.error} />
          {list.loading ? <Loading /> : (
            <Table rows={list.data?.results} empty="No adjustment requests."
              columns={[
                { key: "id", label: "Ref", className: "font-mono text-xs", render: (a) => `ADJ-${a.id}` },
                { key: "product_sku", label: "Product", className: "font-mono" },
                { key: "location_code", label: "Location", className: "font-mono text-xs",
                  render: (a) => `${a.location_code}${a.lot_number ? ` · ${a.lot_number}` : ""}` },
                { key: "quantity", label: "Change", align: "right", render: (a) => (
                  <span className={a.direction === "INCREASE" ? "text-low" : "text-high"}>
                    {a.direction === "INCREASE" ? "+" : "−"}{fmt(a.quantity)}
                  </span>
                ) },
                { key: "reason_code", label: "Reason", render: (a) => (
                  <div><div className="text-xs font-semibold">{a.reason_code.replace("_", " ")}</div>
                    {a.note && <div className="max-w-56 truncate text-xs text-muted">{a.note}</div>}</div>
                ) },
                { key: "requested_by_username", label: "Requested", render: (a) => (
                  <div className="text-xs"><div>{a.requested_by_username}</div>
                    <div className="text-muted">{new Date(a.requested_at).toLocaleString()}</div></div>
                ) },
                { key: "status", label: "Status", render: (a) => (
                  <div>
                    <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold", STATUS_STYLE[a.status])}>
                      {a.auto_approved ? "Applied (auto)" : a.status.charAt(0) + a.status.slice(1).toLowerCase()}
                    </span>
                    {a.reviewed_by_username && <div className="mt-0.5 text-xs text-muted">by {a.reviewed_by_username}</div>}
                  </div>
                ) },
                ...(isManager ? [{ key: "actions", label: "", render: (a) =>
                  a.status === "PENDING" && a.requested_by_username !== user.username
                    ? <ReviewButtons adjustment={a} onDone={list.reload} /> : null }] : []),
              ]} />
          )}
        </Panel>
      </div>
    </>
  );
}

function ReviewButtons({ adjustment, onDone }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  async function review(action) {
    const note = action === "reject" ? window.prompt("Reason for rejecting (optional):") : "";
    if (note === null) return;
    setBusy(true);
    setError(null);
    try {
      await api(`inventory/adjustments/${adjustment.id}/${action}/`, { method: "POST", body: { note } });
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-1.5">
        <Button className="px-3 py-1.5" disabled={busy} onClick={() => review("approve")}><Check className="size-3.5" />Approve</Button>
        <Button variant="ghost" className="px-3 py-1.5" disabled={busy} onClick={() => review("reject")}><X className="size-3.5" />Reject</Button>
      </div>
      {error && <div className="max-w-56 text-right text-xs text-high">{error.message}</div>}
    </div>
  );
}

function RequestForm({ onDone }) {
  const lists = useApi(async () => {
    const [products, locations] = await Promise.all([apiAll("products/"), apiAll("locations/")]);
    return { products, locations: locations.filter((l) => l.kind === "STORAGE" || l.kind === "RECEIVING") };
  });
  const empty = { product: "", lot: "", location: "", direction: "DECREASE", quantity: "", reason_code: "", note: "" };
  const [form, setForm] = useState(empty);
  const [lots, setLots] = useState([]);
  const [balances, setBalances] = useState([]); // where the selected product is stored, with quantities
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const isDecrease = form.direction === "DECREASE";

  useEffect(() => {
    setLots([]);
    setBalances([]);
    setForm((f) => ({ ...f, lot: "", location: "" }));
    if (!form.product) return;
    apiAll("inventory/lots/", { product: form.product }).then(setLots).catch(() => {});
    api("inventory/stock/", { params: { product: form.product } })
      .then((rows) => setBalances(rows.filter((r) => r.quantity > 0)))
      .catch(() => {});
  }, [form.product]);

  // A decrease can only come from a location and lot that actually hold the product.
  const balanceKey = (b) => `${b.location}:${b.lot ?? ""}`;
  const selected = balances.find((b) => balanceKey(b) === `${form.location}:${form.lot}`);
  function pickBalance(key) {
    const b = balances.find((x) => balanceKey(x) === key);
    setForm((f) => ({ ...f, location: b ? String(b.location) : "", lot: b?.lot ? String(b.lot) : "" }));
  }

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setResult(null);
    try {
      const adj = await api("inventory/adjustments/", {
        method: "POST",
        body: { ...form, product: Number(form.product), location: Number(form.location),
                lot: form.lot ? Number(form.lot) : null, quantity: Number(form.quantity) },
      });
      setResult(adj);
      setForm(empty);
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  }

  if (lists.loading) return <Panel title="New adjustment"><Loading /></Panel>;
  return (
    <Panel title="New adjustment">
      <form onSubmit={submit} className="space-y-4">
        <Segmented value={form.direction}
                   onChange={(v) => setForm((f) => ({ ...f, direction: v, lot: "", location: "" }))}
                   options={[["DECREASE", "Decrease"], ["INCREASE", "Increase"]]} />
        <Field label="Product">
          <select className={inputClass} value={form.product} onChange={set("product")} required>
            <option value="">Select…</option>
            {lists.data.products.map((p) => <option key={p.id} value={p.id}>{p.sku} · {p.name}</option>)}
          </select>
        </Field>
        {isDecrease ? (
          <Field label="Stock to adjust" hint={form.product && !balances.length ? "This product has no stock to decrease." : null}>
            <select className={inputClass} value={selected ? balanceKey(selected) : ""} required
                    onChange={(e) => pickBalance(e.target.value)} disabled={!balances.length}>
              <option value="">{form.product ? "Select location and lot…" : "Select a product first"}</option>
              {balances.map((b) => (
                <option key={balanceKey(b)} value={balanceKey(b)}>
                  {b.warehouse_code}/{b.location_code} · {b.lot_number || "no lot"} · {fmt(b.quantity)} on hand
                </option>
              ))}
            </select>
          </Field>
        ) : (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Lot">
              <select className={inputClass} value={form.lot} onChange={set("lot")}>
                <option value="">No lot</option>
                {lots.map((l) => <option key={l.id} value={l.id}>{l.lot_number}</option>)}
              </select>
            </Field>
            <Field label="Location">
              <select className={inputClass} value={form.location} onChange={set("location")} required>
                <option value="">Select…</option>
                {lists.data.locations.map((l) => <option key={l.id} value={l.id}>{l.warehouse_code}/{l.code}</option>)}
              </select>
            </Field>
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Quantity" hint={isDecrease && selected ? `Up to ${fmt(selected.quantity)}` : null}>
            <input className={inputClass} type="number" min="1" max={isDecrease && selected ? selected.quantity : undefined}
                   value={form.quantity} onChange={set("quantity")} required />
          </Field>
          <Field label="Reason code">
            <select className={inputClass} value={form.reason_code} onChange={set("reason_code")} required>
              <option value="">Select…</option>
              {REASONS.map((r) => <option key={r} value={r}>{r.replace("_", " ")}</option>)}
            </select>
          </Field>
        </div>
        <Field label="Note">
          <textarea className={inputClass} rows={2} value={form.note} onChange={set("note")}
                    placeholder="What happened? (e.g. 3 cartons crushed during unloading)" />
        </Field>
        <ErrorNote error={error} />
        {result && (
          <div className={cx("rounded-2xl px-4 py-3 text-sm font-medium",
                             result.status === "APPLIED" ? "bg-low-soft text-low" : "bg-medium-soft text-medium")}>
            ADJ-{result.id} {result.status === "APPLIED" ? "applied to stock." : "sent to a Manager for approval."}
          </div>
        )}
        <Button disabled={saving}><Plus className="size-4" />{saving ? "Sending…" : "Submit adjustment"}</Button>
      </form>
    </Panel>
  );
}
