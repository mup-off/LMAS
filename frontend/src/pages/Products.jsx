import {
  AlertTriangle, ArrowLeft, BrainCircuit, Check, CheckCircle2, Pencil, Plus, Star, Trash2, Truck,
} from "lucide-react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useEffect, useMemo, useState } from "react";
import { api, apiAll } from "../api";
import { money } from "../components/LinesEditor";
import {
  Button, ErrorNote, Field, Loading, PageHeader, Panel, Pill, Segmented, Stat, Table, cx, fmt, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

const MIN_HISTORY_DAYS = 56; // plan §8: about 8 weeks of history before the AI forecast is reliable
const ABC = [
  ["A", "A", "High value · 98% service level"],
  ["B", "B", "95% service level"],
  ["C", "C", "90% service level"],
];

/** /admin/products: the product catalogue (Admin). */
export default function Products() {
  const navigate = useNavigate();
  const location = useLocation();
  const products = useApi(() => apiAll("products/"));
  const known = useApi(() => api("ai/known-products/").catch(() => ({ skus: [], categories: [] })));
  const [filters, setFilters] = useState({ q: "", category: "", abc: "", active: "true" });

  const knownSkus = useMemo(() => new Set(known.data?.skus || []), [known.data]);
  const all = products.data || [];
  const categories = useMemo(
    () => [...new Set([...(known.data?.categories || []), ...all.map((p) => p.category)])].sort(),
    [known.data, all],
  );

  const rows = all.filter((p) => {
    const q = filters.q.trim().toLowerCase();
    return (!q || p.sku.toLowerCase().includes(q) || p.name.toLowerCase().includes(q))
      && (!filters.category || p.category === filters.category)
      && (!filters.abc || p.abc_class === filters.abc)
      && (filters.active === "" || String(p.is_active) === filters.active);
  });
  const active = all.filter((p) => p.is_active);
  const noSupplier = active.filter((p) => !p.supplier_count).length;
  const newToAi = active.filter((p) => !knownSkus.has(p.sku)).length;

  return (
    <>
      <PageHeader code="Administration" title="Products"
        subtitle="Register products, set their costs and service level, and link the suppliers they are bought from. Products are never deleted; deactivate them instead."
        actions={<Button variant="accent" onClick={() => navigate("/admin/products/new")}><Plus className="size-4" />New product</Button>} />
      {location.state?.saved && (
        <div className="rise mb-4 flex items-center gap-2 rounded-2xl bg-low-soft px-4 py-3 text-sm font-medium text-low ring-1 ring-low/20">
          <CheckCircle2 className="size-4" />{location.state.saved}
        </div>
      )}

      <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Active products" value={active.length} delay={0} />
        <Stat label="Without a supplier" value={noSupplier} tone={noSupplier ? "high" : "default"} icon={Truck} delay={60}
              note="cannot be ordered yet" />
        <Stat label="New to the AI models" value={newToAi} tone={newToAi ? "medium" : "default"} icon={BrainCircuit} delay={120}
              note="not in the training data" />
        <Stat label="Categories" value={categories.length} delay={180} note={categories.join(", ")} />
      </div>

      <Panel title="Catalogue" actions={
          <div className="flex flex-wrap items-center gap-2">
            <input className={cx(inputClass, "w-48 py-1.5")} placeholder="Search SKU or name…" value={filters.q}
                   onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
            <select className={cx(inputClass, "w-auto py-1.5")} value={filters.category}
                    onChange={(e) => setFilters({ ...filters, category: e.target.value })}>
              <option value="">All categories</option>
              {categories.map((c) => <option key={c}>{c}</option>)}
            </select>
            <Segmented value={filters.active} onChange={(v) => setFilters({ ...filters, active: v })}
                       options={[["true", "Active"], ["false", "Inactive"], ["", "All"]]} />
          </div>
        }>
          <ErrorNote error={products.error} />
          {products.loading ? <Loading /> : (
            <Table rows={rows} onRowClick={(p) => navigate(`/admin/products/${p.id}`)} empty="No products match."
              columns={[
                { key: "sku", label: "Product", render: (p) => (
                  <div className="pl-1.5">
                    <div className="font-mono font-semibold">{p.sku}</div>
                    <div className="text-xs text-muted">{p.name}</div>
                  </div>
                ) },
                { key: "category", label: "Category" },
                { key: "abc_class", label: "Class", render: (p) => <Pill tone={p.abc_class === "A" ? "accent" : "muted"}>{p.abc_class}</Pill> },
                { key: "unit_cost", label: "Unit cost", align: "right", render: (p) => money(p.unit_cost) },
                { key: "supplier_count", label: "Suppliers", render: (p) => p.supplier_count
                  ? <span className="text-sm">{p.supplier_count}</span>
                  : <Pill tone="high"><AlertTriangle className="size-3" />none</Pill> },
                { key: "ai", label: "AI forecast", render: (p) => <AiReadiness product={p} known={knownSkus.has(p.sku)} /> },
                { key: "is_active", label: "Status", render: (p) => <Pill tone={p.is_active ? "low" : "muted"}>{p.is_active ? "Active" : "Inactive"}</Pill> },
              ]} />
          )}
      </Panel>
    </>
  );
}

/** /admin/products/new and /admin/products/:id: register or edit one product and its suppliers. */
export function ProductFormPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const isNew = !id;
  const data = useApi(async () => {
    const [all, known, product] = await Promise.all([
      apiAll("products/"),
      api("ai/known-products/").catch(() => ({ skus: [], categories: [] })),
      isNew ? Promise.resolve({}) : api(`products/${id}/`),
    ]);
    const categories = [...new Set([...(known.categories || []), ...all.map((p) => p.category)])].sort();
    return { product, categories, trainedCategories: known.categories || [] };
  }, [id]);

  return (
    <>
      <Link to="/admin/products" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Products
      </Link>
      <PageHeader code="Administration" title={isNew ? "New product" : data.data?.product?.sku ? `${data.data.product.sku} · ${data.data.product.name}` : "Edit product"}
        subtitle={isNew
          ? "Register the product, then link the suppliers it is bought from so it can be ordered and assessed by the AI."
          : "Edit the product's details and service level, and the suppliers it is bought from."} />
      {location.state?.saved && (
        <div className="rise mb-4 flex items-center gap-2 rounded-2xl bg-low-soft px-4 py-3 text-sm font-medium text-low ring-1 ring-low/20">
          <CheckCircle2 className="size-4" />{location.state.saved}
        </div>
      )}
      <ErrorNote error={data.error} />
      {data.loading ? <Loading /> : data.data && (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <ProductForm key={id || "new"} product={data.data.product} categories={data.data.categories}
                       trainedCategories={data.data.trainedCategories}
                       onClose={() => navigate("/admin/products")}
                       onSaved={(p) => (isNew
                         ? navigate(`/admin/products/${p.id}`, { state: { saved: `${p.sku} registered. Now link at least one supplier so it can be ordered.` } })
                         : navigate("/admin/products", { state: { saved: `Changes to ${p.sku} saved.` } }))} />
          {isNew ? (
            <Panel code="NEXT" title="Suppliers">
              <p className="text-sm text-muted">After you register the product, this page lets you link the suppliers it is bought from, with their price, minimum order quantity and promised lead time.</p>
            </Panel>
          ) : <SupplierLinks product={data.data.product} onChange={() => {}} />}
        </div>
      )}
    </>
  );
}

function AiReadiness({ product, known }) {
  if (known) return <Pill tone="low"><BrainCircuit className="size-3" />trained</Pill>;
  const enough = product.history_days >= MIN_HISTORY_DAYS;
  return (
    <span title={enough ? "Enough history; include it when the models are retrained"
                        : `About ${MIN_HISTORY_DAYS} days of history are needed for a reliable forecast`}>
      <Pill tone={enough ? "accent" : "medium"}>new · {fmt(product.history_days)} d history</Pill>
    </span>
  );
}

function ProductForm({ product, categories, trainedCategories, onClose, onSaved }) {
  const isNew = !product.id;
  const [form, setForm] = useState({
    sku: product.sku || "", name: product.name || "", category: product.category || "", unit: product.unit || "unit",
    unit_cost: product.unit_cost ?? "0", holding_cost_per_year: product.holding_cost_per_year ?? "0",
    ordering_cost: product.ordering_cost ?? "0", shelf_life_days: product.shelf_life_days ?? "",
    abc_class: product.abc_class || "C", is_active: product.is_active ?? true,
  });
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setSaved(false); };
  const untrainedCategory = form.category && trainedCategories.length && !trainedCategories.includes(form.category);

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const body = { ...form, shelf_life_days: form.shelf_life_days === "" ? null : Number(form.shelf_life_days) };
      const p = await api(isNew ? "products/" : `products/${product.id}/`, { method: isNew ? "POST" : "PATCH", body });
      setSaved(true);
      onSaved(p);
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel title="Details">
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-[150px_1fr] gap-3">
          <Field label="SKU" hint={isNew ? "Unique code, e.g. SKU-0031" : "Cannot be changed"}>
            <input className={cx(inputClass, "font-mono uppercase")} value={form.sku} onChange={set("sku")} required disabled={!isNew} />
          </Field>
          <Field label="Name"><input className={inputClass} value={form.name} onChange={set("name")} required /></Field>
        </div>
        <div className="grid grid-cols-[1fr_120px] gap-3">
          <Field label="Category" hint={untrainedCategory ? "Not a category the AI models were trained on" : null}>
            <input className={cx(inputClass, untrainedCategory && "border-medium")} list="product-categories" value={form.category}
                   onChange={set("category")} required />
            <datalist id="product-categories">{categories.map((c) => <option key={c} value={c} />)}</datalist>
          </Field>
          <Field label="Unit"><input className={inputClass} value={form.unit} onChange={set("unit")} placeholder="unit, kg, box" /></Field>
        </div>

        <div>
          <div className="mb-1.5 text-[13px] font-semibold text-ink/80">ABC class</div>
          <div className="grid grid-cols-3 gap-2">
            {ABC.map(([value, label, desc]) => (
              <button type="button" key={value} onClick={() => { setForm((f) => ({ ...f, abc_class: value })); setSaved(false); }}
                      className={cx("rounded-2xl p-3 text-left ring-1 transition-all",
                                    form.abc_class === value ? "bg-accent-soft/60 ring-accent" : "ring-line hover:ring-ink/30")}>
                <div className="font-display text-xl font-bold">{label}</div>
                <div className="text-[11px] leading-tight text-muted">{desc}</div>
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Unit cost"><input className={cx(inputClass, "font-mono")} type="number" step="0.01" min="0" value={form.unit_cost} onChange={set("unit_cost")} /></Field>
          <Field label="Shelf life (days)" hint="Empty if it does not expire">
            <input className={cx(inputClass, "font-mono")} type="number" min="1" value={form.shelf_life_days} onChange={set("shelf_life_days")} />
          </Field>
          <Field label="Holding cost per unit per year" hint="0 = use the system rate">
            <input className={cx(inputClass, "font-mono")} type="number" step="0.01" min="0" value={form.holding_cost_per_year} onChange={set("holding_cost_per_year")} />
          </Field>
          <Field label="Ordering cost per order" hint="0 = use the system default">
            <input className={cx(inputClass, "font-mono")} type="number" step="0.01" min="0" value={form.ordering_cost} onChange={set("ordering_cost")} />
          </Field>
        </div>

        {!isNew && (
          <label className="flex cursor-pointer items-center justify-between gap-4 rounded-2xl p-3 ring-1 ring-line">
            <span><span className="block text-sm font-semibold">Active</span>
              <span className="block text-xs text-muted">Inactive products are hidden from new orders and the AI assessment.</span></span>
            <input type="checkbox" className="size-5 accent-[var(--color-accent)]" checked={form.is_active}
                   onChange={(e) => { setForm((f) => ({ ...f, is_active: e.target.checked })); setSaved(false); }} />
          </label>
        )}

        <ErrorNote error={error} />
        {saved && <div className="rounded-2xl bg-low-soft px-4 py-2.5 text-sm font-medium text-low">
          Saved.{isNew && " Next, link at least one supplier below so it can be ordered."}
        </div>}
        <div className="flex gap-2">
          <Button variant="accent" disabled={saving}>{saving ? "Saving…" : isNew ? "Register product" : "Save changes"}</Button>
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Panel>
  );
}

function SupplierLinks({ product, onChange }) {
  const links = useApi(() => apiAll("supplier-products/", { product: product.id }), [product.id]);
  const suppliers = useApi(() => apiAll("suppliers/", { is_active: true }));
  const [editing, setEditing] = useState(null); // null | "new" | link id
  const [error, setError] = useState(null);

  const list = links.data || [];
  const linked = new Set(list.map((l) => l.supplier));
  const refresh = () => { links.reload(); onChange(); };

  async function remove(link) {
    if (!window.confirm(`Remove ${link.supplier_code} as a supplier of ${product.sku}?`)) return;
    setError(null);
    try {
      await api(`supplier-products/${link.id}/`, { method: "DELETE" });
      refresh();
    } catch (e) {
      setError(e);
    }
  }

  async function makePreferred(link) {
    setError(null);
    try {
      await api(`supplier-products/${link.id}/`, { method: "PATCH", body: { is_preferred: true } });
      refresh();
    } catch (e) {
      setError(e);
    }
  }

  return (
    <Panel code="M2" title="Suppliers" actions={editing !== "new" && suppliers.data && linked.size < suppliers.data.length && (
      <Button variant="ghost" className="px-3 py-1.5" onClick={() => setEditing("new")}><Plus className="size-3.5" />Link supplier</Button>
    )}>
      <p className="mb-3 text-sm text-muted">
        Price, minimum order quantity and promised lead time per supplier. The preferred supplier is used for reorder recommendations and lead-time predictions.
      </p>
      <ErrorNote error={error || links.error} />
      {links.loading ? <Loading /> : (
        <div className="space-y-2">
          {!list.length && editing !== "new" && (
            <div className="flex items-center gap-2 rounded-2xl bg-high-soft p-3 text-sm font-medium text-high">
              <AlertTriangle className="size-4" />No supplier yet: this product cannot be ordered or assessed by the AI.
            </div>
          )}
          {list.map((l) => editing === l.id ? (
            <LinkForm key={l.id} link={l} product={product} suppliers={suppliers.data || []} linked={linked}
                      onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />
          ) : (
            <div key={l.id} className={cx("flex items-center gap-3 rounded-2xl p-3 ring-1", l.is_preferred ? "bg-accent-soft/40 ring-accent/40" : "ring-line")}>
              <button type="button" onClick={() => !l.is_preferred && makePreferred(l)} title={l.is_preferred ? "Preferred supplier" : "Make preferred"}
                      className={cx("grid size-8 place-items-center rounded-xl transition-colors",
                                    l.is_preferred ? "bg-accent text-accent-ink" : "bg-field text-muted hover:text-accent")}>
                <Star className={cx("size-4", l.is_preferred && "fill-current")} />
              </button>
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{l.supplier_name} <span className="font-mono text-xs text-muted">{l.supplier_code}</span></div>
                <div className="text-xs text-muted">
                  {money(l.unit_price)} each · min. {fmt(l.min_order_qty)} · promised {l.promised_lead_time_days} days
                </div>
              </div>
              <button type="button" onClick={() => setEditing(l.id)} className="rounded-xl p-2 text-muted hover:bg-field hover:text-ink" title="Edit"><Pencil className="size-4" /></button>
              <button type="button" onClick={() => remove(l)} className="rounded-xl p-2 text-muted hover:bg-high-soft hover:text-high" title="Remove"><Trash2 className="size-4" /></button>
            </div>
          ))}
          {editing === "new" && (
            <LinkForm product={product} suppliers={suppliers.data || []} linked={linked} first={!list.length}
                      onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />
          )}
        </div>
      )}
    </Panel>
  );
}

function LinkForm({ link, product, suppliers, linked, first, onCancel, onSaved }) {
  const isNew = !link;
  const [form, setForm] = useState({
    supplier: link?.supplier ?? "", unit_price: link?.unit_price ?? product.unit_cost ?? "",
    min_order_qty: link?.min_order_qty ?? 1, promised_lead_time_days: link?.promised_lead_time_days ?? "",
    is_preferred: link?.is_preferred ?? Boolean(first),
  });
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  useEffect(() => { setError(null); }, [form.supplier]);

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const body = { ...form, product: product.id, supplier: Number(form.supplier) };
      await api(isNew ? "supplier-products/" : `supplier-products/${link.id}/`, { method: isNew ? "POST" : "PATCH", body });
      onSaved();
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3 rounded-2xl bg-field p-3 ring-1 ring-accent/40">
      <Field label="Supplier">
        <select className={cx(inputClass, "bg-panel")} value={form.supplier} onChange={set("supplier")} required disabled={!isNew}>
          <option value="">Select a supplier…</option>
          {suppliers.filter((s) => !isNew || !linked.has(s.id)).map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}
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
        Preferred supplier
      </label>
      <ErrorNote error={error} />
      <div className="flex gap-2">
        <Button className="px-3 py-1.5" disabled={saving}><Check className="size-3.5" />{isNew ? "Link supplier" : "Save"}</Button>
        <Button type="button" variant="ghost" className="px-3 py-1.5" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
