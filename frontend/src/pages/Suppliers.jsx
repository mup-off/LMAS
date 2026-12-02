import { ArrowLeft, Check, CheckCircle2, Download, Pencil, Plus, Star, Trash2 } from "lucide-react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useMemo, useState } from "react";
import { api, apiAll, download } from "../api";
import { money } from "../components/LinesEditor";
import {
  Button, ErrorNote, Field, Loading, PageHeader, Panel, Pill, Segmented, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

const pct = (v) => (v == null ? "—" : `${fmt(v * 100)}%`);

/** /suppliers: Procurement Officer (and Admin) — suppliers and how well they deliver. */
export default function Suppliers() {
  const navigate = useNavigate();
  const location = useLocation();
  const suppliers = useApi(() => apiAll("suppliers/"));
  const perf = useApi(() => api("inbound/supplier-performance/").catch(() => []));
  const [active, setActive] = useState("true");
  const [query, setQuery] = useState("");

  const perfBy = useMemo(() => Object.fromEntries((perf.data || []).map((p) => [p.supplier, p])), [perf.data]);
  const q = query.trim().toLowerCase();
  const rows = (suppliers.data || []).filter((s) => (active === "" || String(s.is_active) === active)
    && (!q || s.code.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)));

  return (
    <>
      <PageHeader code="Procurement" title="Suppliers"
        subtitle="Supplier details, the products each one supplies (price, minimum order, promised lead time), and their delivery record from inspected deliveries."
        actions={<>
          <Button variant="ghost" title="Actual lead times in Model 2's training format, to retrain it"
                  onClick={() => download("inbound/lead-time-history/", { download: "csv" }, "supplier_lead_time_history.csv").catch((e) => window.alert(e.message))}>
            <Download className="size-4" />Lead-time history (CSV)
          </Button>
          <Button variant="accent" onClick={() => navigate("/suppliers/new")}><Plus className="size-4" />New supplier</Button>
        </>} />
      {location.state?.saved && (
        <div className="rise mb-4 flex items-center gap-2 rounded-2xl bg-low-soft px-4 py-3 text-sm font-medium text-low ring-1 ring-low/20">
          <CheckCircle2 className="size-4" />{location.state.saved}
        </div>
      )}
        <Panel title="Suppliers" actions={
          <div className="flex flex-wrap items-center gap-2">
            <input className={cx(inputClass, "w-48 py-1.5")} placeholder="Search code or name…" value={query}
                   onChange={(e) => setQuery(e.target.value)} />
            <Segmented value={active} onChange={setActive} options={[["true", "Active"], ["false", "Inactive"], ["", "All"]]} />
          </div>
        }>
          <ErrorNote error={suppliers.error} />
          {suppliers.loading ? <Loading /> : (
            <Table rows={rows} onRowClick={(s) => navigate(`/suppliers/${s.id}`)} empty={q ? "No suppliers match." : "No suppliers."}
              columns={[
                { key: "code", label: "Supplier", render: (s) => (
                  <div className="pl-1.5"><div className="font-semibold">{s.name}</div><div className="font-mono text-xs text-muted">{s.code}</div></div>
                ) },
                { key: "contact", label: "Contact", className: "text-sm", render: (s) => [s.contact_person, s.phone].filter(Boolean).join(" · ") || "—" },
                { key: "accepted", label: "Accepts POs", align: "right", render: (s) => {
                  const p = perfBy[s.id];
                  return p?.acceptance_rate == null ? "—" : <span className={cx(p.acceptance_rate < 0.9 && "font-semibold text-medium")}>{pct(p.acceptance_rate)}</span>;
                } },
                { key: "response", label: "Replies in", align: "right", render: (s) => perfBy[s.id]?.avg_response_hours == null ? "—" : `${fmt(perfBy[s.id].avg_response_hours, 1)} h` },
                { key: "deliveries", label: "Deliveries", align: "right", render: (s) => fmt(perfBy[s.id]?.deliveries ?? 0) },
                { key: "on_time", label: "On time", align: "right", render: (s) => {
                  const p = perfBy[s.id];
                  return p ? <span className={cx(p.on_time_rate < 0.8 && "font-semibold text-high")}>{pct(p.on_time_rate)}</span> : "—";
                } },
                { key: "delay", label: "Avg delay", align: "right", render: (s) => perfBy[s.id] ? `${perfBy[s.id].avg_delay_days} d` : "—" },
                { key: "fill", label: "Fill rate", align: "right", render: (s) => {
                  const p = perfBy[s.id];
                  return p ? <span className={cx(p.fill_rate < 0.95 && "font-semibold text-medium")}>{pct(p.fill_rate)}</span> : "—";
                } },
                { key: "rejected", label: "Rejected", align: "right", render: (s) => pct(perfBy[s.id]?.rejection_rate) },
                { key: "is_active", label: "Status", render: (s) => <Pill tone={s.is_active ? "low" : "muted"}>{s.is_active ? "Active" : "Inactive"}</Pill> },
              ]} />
          )}
        </Panel>
    </>
  );
}

/** /suppliers/new and /suppliers/:id: add or edit one supplier, its products and its delivery record. */
export function SupplierFormPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const isNew = !id;
  const supplier = useApi(() => (isNew ? Promise.resolve({}) : api(`suppliers/${id}/`)), [id]);
  const perf = useApi(() => (isNew ? Promise.resolve([]) : api("inbound/supplier-performance/", { params: { supplier: id } }).catch(() => [])), [id]);
  const s = supplier.data;

  return (
    <>
      <Link to="/suppliers" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Suppliers
      </Link>
      <PageHeader code="Procurement" title={isNew ? "New supplier" : s?.name ? `${s.code} · ${s.name}` : "Edit supplier"}
        subtitle={isNew
          ? "Add the supplier's details, then the products it supplies with their price, minimum order and promised lead time."
          : "Edit the supplier's details and the products it supplies, and review its delivery record."} />
      {location.state?.saved && (
        <div className="rise mb-4 flex items-center gap-2 rounded-2xl bg-low-soft px-4 py-3 text-sm font-medium text-low ring-1 ring-low/20">
          <CheckCircle2 className="size-4" />{location.state.saved}
        </div>
      )}
      <ErrorNote error={supplier.error} />
      {supplier.loading ? <Loading /> : s && (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="space-y-5">
            <SupplierForm key={id || "new"} supplier={s} onClose={() => navigate("/suppliers")}
                          onSaved={(saved) => (isNew
                            ? navigate(`/suppliers/${saved.id}`, { state: { saved: `${saved.code} added. Now add the products it supplies.` } })
                            : navigate("/suppliers", { state: { saved: `Changes to ${saved.code} saved.` } }))} />
            {!isNew && <DeliveryRecord p={perf.data?.[0]} loading={perf.loading} />}
          </div>
          {isNew ? (
            <Panel code="NEXT" title="Products supplied">
              <p className="text-sm text-muted">After you add the supplier, this page lets you list the products it supplies, with price, minimum order quantity and promised lead time.</p>
            </Panel>
          ) : <SupplierOffers supplier={s} />}
        </div>
      )}
    </>
  );
}

function DeliveryRecord({ p, loading }) {
  return (
    <Panel code="M2" title="Delivery record">
      {loading ? <Loading /> : !p ? (
        <p className="text-sm text-muted">No inspected deliveries from this supplier yet.</p>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-muted">Deliveries</dt><dd className="text-right font-mono">{p.deliveries}</dd>
            <dt className="text-muted">On time</dt><dd className={cx("text-right font-mono font-semibold", p.on_time_rate < 0.8 && "text-high")}>{pct(p.on_time_rate)}</dd>
            <dt className="text-muted">Average delay</dt><dd className="text-right font-mono">{p.avg_delay_days} days</dd>
            <dt className="text-muted">Average lead time</dt><dd className="text-right font-mono">{p.avg_lead_time_days ?? "—"} days</dd>
            <dt className="text-muted">Fill rate</dt><dd className={cx("text-right font-mono font-semibold", p.fill_rate < 0.95 && "text-medium")}>{pct(p.fill_rate)}</dd>
            <dt className="text-muted">Rejected</dt><dd className="text-right font-mono">{pct(p.rejection_rate)}</dd>
            <dt className="text-muted">Orders sent</dt><dd className="text-right font-mono">{fmt(p.orders_sent || 0)}</dd>
            <dt className="text-muted">Orders accepted</dt><dd className="text-right font-mono">{pct(p.acceptance_rate)}</dd>
            <dt className="text-muted">Average reply time</dt><dd className="text-right font-mono">{p.avg_response_hours == null ? "—" : `${fmt(p.avg_response_hours, 1)} h`}</dd>
            <dt className="text-muted">Delivery dates changed</dt><dd className="text-right font-mono">{fmt(p.date_changes || 0)}</dd>
          </dl>
          <p className="mt-3 text-xs text-muted">Fill rate = units delivered ÷ units expected, from inspected deliveries.</p>
        </>
      )}
    </Panel>
  );
}

function SupplierForm({ supplier, onClose, onSaved }) {
  const isNew = !supplier.id;
  const [form, setForm] = useState({
    code: supplier.code || "", name: supplier.name || "", contact_person: supplier.contact_person || "",
    email: supplier.email || "", phone: supplier.phone || "", address: supplier.address || "",
    is_active: supplier.is_active ?? true,
  });
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setSaving(true); setError(null);
    try {
      const s = await api(isNew ? "suppliers/" : `suppliers/${supplier.id}/`, { method: isNew ? "POST" : "PATCH", body: form });
      onSaved(s);
    } catch (err) { setError(err); } finally { setSaving(false); }
  }

  return (
    <Panel title="Details">
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-[140px_1fr] gap-3">
          <Field label="Code"><input className={cx(inputClass, "font-mono uppercase")} value={form.code} onChange={set("code")} required disabled={!isNew} placeholder="SUP-009" /></Field>
          <Field label="Name"><input className={inputClass} value={form.name} onChange={set("name")} required /></Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Contact person"><input className={inputClass} value={form.contact_person} onChange={set("contact_person")} /></Field>
          <Field label="Phone"><input className={inputClass} value={form.phone} onChange={set("phone")} /></Field>
        </div>
        <Field label="Email"><input className={inputClass} type="email" value={form.email} onChange={set("email")} /></Field>
        <Field label="Address"><textarea className={inputClass} rows={2} value={form.address} onChange={set("address")} /></Field>
        {!isNew && (
          <label className="flex items-center justify-between gap-4 rounded-2xl p-3 ring-1 ring-line">
            <span><span className="block text-sm font-semibold">Active</span><span className="block text-xs text-muted">Inactive suppliers are not offered for new orders.</span></span>
            <input type="checkbox" className="size-5 accent-[var(--color-accent)]" checked={form.is_active}
                   onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))} />
          </label>
        )}
        <ErrorNote error={error} />
        <div className="flex gap-2">
          <Button variant="accent" disabled={saving}>{saving ? "Saving…" : isNew ? "Add supplier" : "Save changes"}</Button>
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Panel>
  );
}

function SupplierOffers({ supplier }) {
  const offers = useApi(() => apiAll("supplier-products/", { supplier: supplier.id }), [supplier.id]);
  const products = useApi(() => apiAll("products/", { is_active: true }));
  const [editing, setEditing] = useState(null); // null | "new" | offer id
  const [error, setError] = useState(null);
  const list = offers.data || [];
  const used = new Set(list.map((o) => o.product));

  async function remove(o) {
    if (!window.confirm(`Stop buying ${o.product_sku} from ${supplier.code}?`)) return;
    setError(null);
    try { await api(`supplier-products/${o.id}/`, { method: "DELETE" }); offers.reload(); } catch (e) { setError(e); }
  }

  return (
    <Panel title="Products supplied" actions={editing !== "new" && (
      <Button variant="ghost" className="px-3 py-1.5" onClick={() => setEditing("new")}><Plus className="size-3.5" />Add product</Button>
    )}>
      <ErrorNote error={error || offers.error} />
      {offers.loading ? <Loading /> : (
        <div className="space-y-2">
          {!list.length && editing !== "new" && <p className="text-sm text-muted">This supplier does not supply any product yet.</p>}
          {list.map((o) => editing === o.id ? (
            <OfferForm key={o.id} offer={o} supplier={supplier} products={products.data || []} used={used}
                       onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); offers.reload(); }} />
          ) : (
            <div key={o.id} className="flex items-center gap-3 rounded-2xl p-3 ring-1 ring-line">
              <Star className={cx("size-4 shrink-0", o.is_preferred ? "fill-current text-accent" : "text-line")}
                    title={o.is_preferred ? "Preferred supplier for this product" : ""} />
              <div className="min-w-0 flex-1">
                <div className="font-mono font-semibold">{o.product_sku}</div>
                <div className="text-xs text-muted">{money(o.unit_price)} each · min. {fmt(o.min_order_qty)} · promised {o.promised_lead_time_days} days{o.is_preferred && " · preferred"}</div>
              </div>
              <button type="button" onClick={() => setEditing(o.id)} className="rounded-xl p-2 text-muted hover:bg-field hover:text-ink" title="Edit"><Pencil className="size-4" /></button>
              <button type="button" onClick={() => remove(o)} className="rounded-xl p-2 text-muted hover:bg-high-soft hover:text-high" title="Remove"><Trash2 className="size-4" /></button>
            </div>
          ))}
          {editing === "new" && (
            <OfferForm supplier={supplier} products={products.data || []} used={used}
                       onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); offers.reload(); }} />
          )}
        </div>
      )}
    </Panel>
  );
}

function OfferForm({ offer, supplier, products, used, onCancel, onSaved }) {
  const isNew = !offer;
  const [form, setForm] = useState({
    product: offer?.product ?? "", unit_price: offer?.unit_price ?? "", min_order_qty: offer?.min_order_qty ?? 1,
    promised_lead_time_days: offer?.promised_lead_time_days ?? "", is_preferred: offer?.is_preferred ?? false,
  });
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setSaving(true); setError(null);
    try {
      const body = { ...form, supplier: supplier.id, product: Number(form.product) };
      await api(isNew ? "supplier-products/" : `supplier-products/${offer.id}/`, { method: isNew ? "POST" : "PATCH", body });
      onSaved();
    } catch (err) { setError(err); setSaving(false); }
  }

  return (
    <form onSubmit={submit} className="space-y-3 rounded-2xl bg-field p-3 ring-1 ring-accent/40">
      <Field label="Product">
        <select className={cx(inputClass, "bg-panel")} value={form.product} onChange={set("product")} required disabled={!isNew}>
          <option value="">Select a product…</option>
          {products.filter((p) => !isNew || !used.has(p.id)).map((p) => <option key={p.id} value={p.id}>{p.sku} · {p.name}</option>)}
        </select>
      </Field>
      <div className="grid grid-cols-3 gap-2">
        <Field label="Unit price"><input className={cx(inputClass, "bg-panel font-mono")} type="number" step="0.01" min="0" required value={form.unit_price} onChange={set("unit_price")} /></Field>
        <Field label="Min. order"><input className={cx(inputClass, "bg-panel font-mono")} type="number" min="1" required value={form.min_order_qty} onChange={set("min_order_qty")} /></Field>
        <Field label="Lead time (d)"><input className={cx(inputClass, "bg-panel font-mono")} type="number" min="1" required value={form.promised_lead_time_days} onChange={set("promised_lead_time_days")} /></Field>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={form.is_preferred}
               onChange={(e) => setForm((f) => ({ ...f, is_preferred: e.target.checked }))} />
        Preferred supplier for this product (used for reorder recommendations)
      </label>
      <ErrorNote error={error} />
      <div className="flex gap-2">
        <Button className="px-3 py-1.5" disabled={saving}><Check className="size-3.5" />{isNew ? "Add" : "Save"}</Button>
        <Button type="button" variant="ghost" className="px-3 py-1.5" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
