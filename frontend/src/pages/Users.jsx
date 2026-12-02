import { Pencil, Plus, UserX, UserCheck } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import {
  Button, ErrorNote, SidePanel, Field, Loading, PageHeader, Panel, Segmented, Table, cx, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

const ROLES = [
  ["ADMIN", "Admin", "Users and permissions; suppliers, products, warehouses and settings; every module, report and AI analytics"],
  ["MANAGER", "Logistics Manager", "Dashboards, AI predictions, alerts; approves AI replenishment recommendations"],
  ["STOREKEEPER", "Warehouse Staff", "Receiving and inspection, locations, stock movements, picking and packing, stock condition"],
  ["PROCUREMENT", "Procurement Officer", "Suppliers, purchase orders, supplier performance, reorder recommendations"],
  ["DISPATCHER", "Dispatch Staff", "Customer orders, shipments, dispatch and delivery status"],
];
const ROLE_STYLE = {
  ADMIN: "bg-chrome text-chrome-ink", MANAGER: "bg-accent-soft text-accent", STOREKEEPER: "bg-low-soft text-low",
  PROCUREMENT: "bg-high-soft text-high", DISPATCHER: "bg-medium-soft text-medium",
};

export default function Users() {
  const { user: me } = useAuth();
  const [active, setActive] = useState("true");
  const list = useApi(() => api("auth/users/", { params: { is_active: active, page_size: 200 } }), [active]);
  const [editing, setEditing] = useState(null); // null | {} (new) | user
  const [error, setError] = useState(null);

  async function toggleActive(u) {
    setError(null);
    try {
      if (u.is_active) {
        if (!window.confirm(`Deactivate ${u.username}? They will no longer be able to sign in.`)) return;
        await api(`auth/users/${u.id}/`, { method: "DELETE" });
      } else {
        await api(`auth/users/${u.id}/`, { method: "PATCH", body: { is_active: true } });
      }
      list.reload();
    } catch (e) {
      setError(e);
    }
  }

  return (
    <>
      <PageHeader code="Administration" title="Users and roles"
                  subtitle="Create accounts, assign roles and deactivate people who have left. Accounts are never deleted, so their history stays traceable."
                  actions={<Button variant="accent" onClick={() => setEditing({})}><Plus className="size-4" />New user</Button>} />
      <ErrorNote error={error} />

      <div className={cx("grid gap-5", editing && "2xl:grid-cols-[minmax(0,1fr)_400px]")}>
        <Panel title="Accounts" actions={<Segmented value={active} onChange={setActive}
                                                    options={[["true", "Active"], ["false", "Deactivated"]]} />}>
          {list.loading ? <Loading /> : (
            <Table rows={list.data?.results} empty="No users."
              columns={[
                { key: "username", label: "User", render: (u) => (
                  <div className="flex items-center gap-3 pl-1.5">
                    <div className="grid size-9 place-items-center rounded-xl bg-field font-display font-bold ring-1 ring-line">
                      {(u.first_name?.[0] || u.username[0]).toUpperCase()}
                    </div>
                    <div>
                      <div className="font-semibold">{[u.first_name, u.last_name].filter(Boolean).join(" ") || u.username}</div>
                      <div className="text-xs text-muted">@{u.username}{u.email && ` · ${u.email}`}</div>
                    </div>
                  </div>
                ) },
                { key: "role", label: "Role", render: (u) => (
                  <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold", ROLE_STYLE[u.role])}>
                    {ROLES.find((r) => r[0] === u.role)?.[1]}
                  </span>
                ) },
                { key: "phone", label: "Phone", className: "text-sm", render: (u) => u.phone || "—" },
                { key: "last_login", label: "Last sign-in", className: "text-xs text-muted",
                  render: (u) => (u.last_login ? new Date(u.last_login).toLocaleString() : "Never") },
                { key: "actions", label: "", render: (u) => (
                  <div className="flex justify-end gap-1.5">
                    <Button variant="ghost" className="px-3 py-1.5" onClick={() => setEditing(u)}><Pencil className="size-3.5" />Edit</Button>
                    {u.id !== me.id && (
                      <Button variant="ghost" className="px-3 py-1.5" onClick={() => toggleActive(u)}>
                        {u.is_active ? <><UserX className="size-3.5" />Deactivate</> : <><UserCheck className="size-3.5" />Reactivate</>}
                      </Button>
                    )}
                  </div>
                ) },
              ]} />
          )}
        </Panel>

        {editing && <SidePanel key={editing.id || "new"}><UserForm user={editing}
                              onClose={() => setEditing(null)} onSaved={() => { setEditing(null); list.reload(); }} /></SidePanel>}
      </div>
    </>
  );
}

function UserForm({ user, onClose, onSaved }) {
  const isNew = !user.id;
  const [form, setForm] = useState({
    username: user.username || "", first_name: user.first_name || "", last_name: user.last_name || "",
    email: user.email || "", phone: user.phone || "", role: user.role || "STOREKEEPER", password: "",
  });
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    const body = { ...form };
    if (!body.password) delete body.password;
    try {
      await api(isNew ? "auth/users/" : `auth/users/${user.id}/`, { method: isNew ? "POST" : "PATCH", body });
      onSaved();
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  }

  return (
    <Panel title={isNew ? "New user" : `Edit ${user.username}`}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <Field label="First name"><input className={inputClass} value={form.first_name} onChange={set("first_name")} /></Field>
          <Field label="Last name"><input className={inputClass} value={form.last_name} onChange={set("last_name")} /></Field>
        </div>
        <Field label="Username">
          <input className={inputClass} value={form.username} onChange={set("username")} required disabled={!isNew} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Email"><input className={inputClass} type="email" value={form.email} onChange={set("email")} /></Field>
          <Field label="Phone" hint="For Critical alert SMS"><input className={inputClass} value={form.phone} onChange={set("phone")} /></Field>
        </div>
        <div>
          <div className="mb-1.5 text-[13px] font-semibold text-ink/80">Role</div>
          <div className="space-y-2">
            {ROLES.map(([value, label, desc]) => (
              <label key={value}
                     className={cx("flex cursor-pointer items-start gap-3 rounded-2xl p-3 ring-1 transition-all",
                                   form.role === value ? "bg-accent-soft/60 ring-accent" : "ring-line hover:ring-ink/30")}>
                <input type="radio" name="role" value={value} checked={form.role === value} onChange={set("role")}
                       className="mt-1 accent-[var(--color-accent)]" />
                <span><span className="block text-sm font-semibold">{label}</span>
                  <span className="block text-xs text-muted">{desc}</span></span>
              </label>
            ))}
          </div>
        </div>
        <Field label={isNew ? "Password" : "New password"} hint={isNew ? "At least 8 characters" : "Leave empty to keep the current password"}>
          <input className={inputClass} type="password" autoComplete="new-password" value={form.password}
                 onChange={set("password")} required={isNew} minLength={8} />
        </Field>
        <ErrorNote error={error} />
        <div className="flex gap-2">
          <Button disabled={saving}>{saving ? "Saving…" : isNew ? "Create user" : "Save changes"}</Button>
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Panel>
  );
}
