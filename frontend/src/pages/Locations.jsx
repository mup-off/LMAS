import { Check, Plus, Warehouse as WarehouseIcon, X } from "lucide-react";
import { useMemo, useState } from "react";
import { api, apiAll } from "../api";
import { useAuth } from "../auth";
import { Button, ErrorNote, Field, Loading, PageHeader, Panel, Pill, Segmented, SidePanel, Table, cx, fmt, inputClass } from "../components/ui";
import { useApi } from "../useApi";

const KINDS = [["STORAGE", "Storage bin"], ["RECEIVING", "Receiving dock"], ["STAGING", "Dispatch staging"]];
const KIND_TONE = { STORAGE: "muted", RECEIVING: "accent", STAGING: "medium" };

/** Warehouse Staff: storage locations (zone, aisle, bin). The Admin also adds warehouses. */
export default function Locations() {
  const { can } = useAuth();
  const data = useApi(async () => {
    const [warehouses, locations, stock] = await Promise.all([
      apiAll("warehouses/"), apiAll("locations/"), api("inventory/stock/"),
    ]);
    const perLocation = {};
    stock.forEach((s) => {
      const e = (perLocation[s.location] ||= { units: 0, products: new Set() });
      e.units += s.quantity;
      e.products.add(s.product);
    });
    return { warehouses, locations, perLocation };
  });
  const [warehouse, setWarehouse] = useState("");
  const [editing, setEditing] = useState(null); // null | "new" | location id | "warehouse"

  const whs = data.data?.warehouses || [];
  const current = warehouse || (whs[0] ? String(whs[0].id) : "");
  const rows = useMemo(() => (data.data?.locations || []).filter((l) => String(l.warehouse) === current), [data.data, current]);
  const editingLoc = editing === "new" ? {} : rows.find((l) => l.id === editing);

  return (
    <>
      <PageHeader code="Warehouse" title="Storage locations"
        subtitle="Zones, aisles and bins, plus the receiving dock and dispatch staging area. Deactivate a location instead of deleting it; it must be empty first."
        actions={<>
          {can("ADMIN") && <Button variant="ghost" onClick={() => setEditing("warehouse")}><WarehouseIcon className="size-4" />New warehouse</Button>}
          <Button variant="accent" onClick={() => setEditing("new")} disabled={!current}><Plus className="size-4" />New location</Button>
        </>} />
      <ErrorNote error={data.error} />
      {data.loading ? <Loading /> : (
        <div className={cx("grid gap-5", editing && "2xl:grid-cols-[minmax(0,1fr)_440px]")}>
          <Panel title="Locations" actions={whs.length > 1 && (
            <Segmented value={current} onChange={setWarehouse} options={whs.map((w) => [String(w.id), w.code])} />
          )}>
            <Table rows={rows} onRowClick={(l) => setEditing(l.id)} empty="No locations in this warehouse yet."
              columns={[
                { key: "code", label: "Code", render: (l) => <span className="pl-1.5 font-mono font-semibold">{l.code}</span> },
                { key: "kind", label: "Type", render: (l) => <Pill tone={KIND_TONE[l.kind]}>{KINDS.find((k) => k[0] === l.kind)?.[1]}</Pill> },
                { key: "zone", label: "Zone / aisle / bin", className: "font-mono text-xs", render: (l) => [l.zone, l.aisle, l.bin].filter(Boolean).join(" / ") || "—" },
                { key: "products", label: "Products", align: "right", render: (l) => fmt(data.data.perLocation[l.id]?.products.size || 0) },
                { key: "units", label: "Units", align: "right", render: (l) => fmt(data.data.perLocation[l.id]?.units || 0) },
                { key: "is_active", label: "Status", render: (l) => <Pill tone={l.is_active ? "low" : "muted"}>{l.is_active ? "Active" : "Inactive"}</Pill> },
              ]} />
          </Panel>
          {editing === "warehouse" && (
            <SidePanel><WarehouseForm onClose={() => setEditing(null)} onSaved={(w) => { setEditing(null); setWarehouse(String(w.id)); data.reload(); }} /></SidePanel>
          )}
          {editingLoc && (
            <SidePanel key={editing}>
              <LocationForm location={editingLoc} warehouseId={current} units={data.data.perLocation[editingLoc.id]?.units || 0}
                            onClose={() => setEditing(null)} onSaved={() => { setEditing(null); data.reload(); }} />
            </SidePanel>
          )}
        </div>
      )}
    </>
  );
}

function LocationForm({ location, warehouseId, units, onClose, onSaved }) {
  const isNew = !location.id;
  const [form, setForm] = useState({
    code: location.code || "", kind: location.kind || "STORAGE", zone: location.zone || "", aisle: location.aisle || "",
    bin: location.bin || "", is_active: location.is_active ?? true,
  });
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const suggested = [form.zone, form.aisle, form.bin].filter(Boolean).join("-");

  async function submit(e) {
    e.preventDefault();
    if (!form.is_active && units > 0) {
      setError(new Error(`This location still holds ${fmt(units)} units. Move them out before deactivating it.`));
      return;
    }
    setSaving(true); setError(null);
    try {
      const body = { ...form, code: form.code || suggested, warehouse: Number(warehouseId) };
      await api(isNew ? "locations/" : `locations/${location.id}/`, { method: isNew ? "POST" : "PATCH", body });
      onSaved();
    } catch (err) { setError(err); setSaving(false); }
  }

  return (
    <Panel title={isNew ? "New location" : `Edit ${location.code}`}
           actions={<button type="button" onClick={onClose} className="rounded-full p-1.5 text-muted hover:bg-field hover:text-ink" title="Close"><X className="size-4" /></button>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Type">
          <Segmented value={form.kind} onChange={(v) => setForm((f) => ({ ...f, kind: v }))} options={KINDS.map(([v, l]) => [v, l.split(" ")[0]])} />
        </Field>
        <div className="grid grid-cols-3 gap-2">
          <Field label="Zone"><input className={cx(inputClass, "font-mono uppercase")} value={form.zone} onChange={set("zone")} placeholder="A" /></Field>
          <Field label="Aisle"><input className={cx(inputClass, "font-mono")} value={form.aisle} onChange={set("aisle")} placeholder="03" /></Field>
          <Field label="Bin"><input className={cx(inputClass, "font-mono")} value={form.bin} onChange={set("bin")} placeholder="02" /></Field>
        </div>
        <Field label="Code" hint={suggested && !form.code ? `Leave empty to use ${suggested}` : "Printed on the bin label and scanned when picking"}>
          <input className={cx(inputClass, "font-mono uppercase")} value={form.code} onChange={set("code")} placeholder={suggested || "A-03-02"} required={!suggested} />
        </Field>
        {!isNew && (
          <label className="flex items-center justify-between gap-4 rounded-2xl p-3 ring-1 ring-line">
            <span><span className="block text-sm font-semibold">Active</span>
              <span className="block text-xs text-muted">{units ? `Holds ${fmt(units)} units` : "Empty"}</span></span>
            <input type="checkbox" className="size-5 accent-[var(--color-accent)]" checked={form.is_active}
                   onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))} />
          </label>
        )}
        <ErrorNote error={error} />
        <Button disabled={saving}><Check className="size-4" />{saving ? "Saving…" : isNew ? "Add location" : "Save changes"}</Button>
      </form>
    </Panel>
  );
}

function WarehouseForm({ onClose, onSaved }) {
  const [form, setForm] = useState({ code: "", name: "", address: "" });
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setSaving(true); setError(null);
    try {
      const w = await api("warehouses/", { method: "POST", body: form });
      // Every warehouse needs a receiving dock and a dispatch staging area.
      await api("locations/", { method: "POST", body: { warehouse: w.id, code: "DOCK", kind: "RECEIVING" } });
      await api("locations/", { method: "POST", body: { warehouse: w.id, code: "STAGE", kind: "STAGING" } });
      onSaved(w);
    } catch (err) { setError(err); setSaving(false); }
  }

  return (
    <Panel title="New warehouse" actions={<button type="button" onClick={onClose} className="rounded-full p-1.5 text-muted hover:bg-field hover:text-ink"><X className="size-4" /></button>}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-[120px_1fr] gap-3">
          <Field label="Code"><input className={cx(inputClass, "font-mono uppercase")} value={form.code} onChange={set("code")} required placeholder="WH-02" /></Field>
          <Field label="Name"><input className={inputClass} value={form.name} onChange={set("name")} required /></Field>
        </div>
        <Field label="Address"><textarea className={inputClass} rows={2} value={form.address} onChange={set("address")} /></Field>
        <p className="text-xs text-muted">A receiving dock (DOCK) and a dispatch staging area (STAGE) are created with it.</p>
        <ErrorNote error={error} />
        <Button disabled={saving}>{saving ? "Saving…" : "Add warehouse"}</Button>
      </form>
    </Panel>
  );
}
