import { ArrowLeft, CheckCircle2, Pencil, Plus, Search, UserCheck, UserX } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, apiAll } from "../api";
import { useAuth } from "../auth";
import {
  Button, ErrorNote, Field, Loading, PageHeader, Panel, Segmented, Table, cx, inputClass,
} from "../components/ui";
import { useApi } from "../useApi";

const ROLES = [
  ["ADMIN", "Admin", "Users and permissions; suppliers, products, warehouses and settings; every module, report and AI analytics"],
  ["MANAGER", "Logistics Manager", "Dashboards, AI predictions, alerts; approves AI replenishment recommendations"],
  ["STOREKEEPER", "Warehouse Staff", "Receiving and inspection, locations, stock movements, picking and packing, stock condition"],
  ["PROCUREMENT", "Procurement Officer", "Suppliers, purchase orders, supplier performance, reorder recommendations"],
  ["DISPATCHER", "Dispatch Staff", "Customer orders, shipments, dispatch and delivery status"],
  ["SUPPLIER", "Supplier (external)", "Supplier portal only: its own purchase orders, responses, delivery notices and performance"],
];
const ROLE_STYLE = {
  ADMIN: "bg-chrome text-chrome-ink", MANAGER: "bg-accent-soft text-accent", STOREKEEPER: "bg-low-soft text-low",
  PROCUREMENT: "bg-high-soft text-high", DISPATCHER: "bg-medium-soft text-medium", SUPPLIER: "bg-field text-ink ring-1 ring-line",
};

function RolePill({ role }) {
  return (
    <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap", ROLE_STYLE[role])}>
      {ROLES.find((r) => r[0] === role)?.[1] || role}
    </span>
  );
}

/** /admin/users: the list of accounts. */
export default function Users() {
  const { user: me } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [active, setActive] = useState("true");
  const [role, setRole] = useState("");
  const [query, setQuery] = useState("");
  const list = useApi(() => api("auth/users/", { params: { is_active: active, role, page_size: 200 } }), [active, role]);
  const [error, setError] = useState(null);
  const saved = location.state?.saved; // message from the create/edit page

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

  const q = query.trim().toLowerCase();
  const rows = (list.data?.results || []).filter((u) => !q
    || [u.username, u.first_name, u.last_name, u.email].some((v) => v?.toLowerCase().includes(q)));

  return (
    <>
      <PageHeader code="Administration" title="Users"
                  subtitle="Everyone who can sign in, with their role and last sign-in. Accounts are never deleted, so their history stays traceable; deactivate people who have left."
                  actions={<Button variant="accent" onClick={() => navigate("/admin/users/new")}><Plus className="size-4" />New user</Button>} />
      {saved && (
        <div className="rise mb-4 flex items-center gap-2 rounded-2xl bg-low-soft px-4 py-3 text-sm font-medium text-low ring-1 ring-low/20">
          <CheckCircle2 className="size-4" />{saved}
        </div>
      )}
      <ErrorNote error={error} />

      <Panel title="Accounts" actions={
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted" />
            <input className={cx(inputClass, "w-52 py-1.5 pl-8")} placeholder="Search name or email…" value={query}
                   onChange={(e) => setQuery(e.target.value)} />
          </div>
          <select className={cx(inputClass, "w-auto py-1.5")} value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">All roles</option>
            {ROLES.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
          <Segmented value={active} onChange={setActive} options={[["true", "Active"], ["false", "Deactivated"]]} />
        </div>
      }>
        {list.loading ? <Loading /> : (
          <Table rows={rows} empty={q || role ? "No users match." : "No users."} onRowClick={(u) => navigate(`/admin/users/${u.id}`)}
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
                <div><RolePill role={u.role} />{u.supplier_name && <div className="mt-0.5 text-xs text-muted">{u.supplier_name}</div>}</div>
              ) },
              { key: "phone", label: "Phone", className: "text-sm", render: (u) => u.phone || "—" },
              { key: "last_login", label: "Last sign-in", className: "text-xs text-muted",
                render: (u) => (u.last_login ? new Date(u.last_login).toLocaleString() : "Never") },
              { key: "actions", label: "", render: (u) => (
                <div className="flex justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                  <Button variant="ghost" className="px-3 py-1.5" onClick={() => navigate(`/admin/users/${u.id}`)}><Pencil className="size-3.5" />Edit</Button>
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
    </>
  );
}

/** /admin/users/new and /admin/users/:id: create or edit one account. */
export function UserFormPage() {
  const { id } = useParams();
  const isNew = !id;
  const existing = useApi(() => (isNew ? Promise.resolve({}) : api(`auth/users/${id}/`)), [id]);

  return (
    <>
      <Link to="/admin/users" className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-panel px-3 py-1.5 text-sm font-medium text-muted shadow-card ring-1 ring-line/60 hover:text-ink">
        <ArrowLeft className="size-3.5" /> Users
      </Link>
      <PageHeader code="Administration" title={isNew ? "New user" : "Edit user"}
                  subtitle={isNew
                    ? "Create an account and choose its role. The role decides which pages and actions the person can use."
                    : "Change the person's details or role, or set a new password."} />
      <ErrorNote error={existing.error} />
      {existing.loading ? <Loading /> : existing.data && <UserForm key={id || "new"} user={existing.data} />}
    </>
  );
}

function UserForm({ user }) {
  const navigate = useNavigate();
  const { user: me } = useAuth();
  const isNew = !user.id;
  const [form, setForm] = useState({
    username: user.username || "", first_name: user.first_name || "", last_name: user.last_name || "",
    email: user.email || "", phone: user.phone || "", role: user.role || "STOREKEEPER", password: "",
    supplier: user.supplier || "",
  });
  const suppliers = useApi(() => apiAll("suppliers/", { is_active: true }));
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const mismatch = form.password && confirm && form.password !== confirm;
  const isSelf = me?.id === user.id;

  async function submit(e) {
    e.preventDefault();
    if (form.password !== confirm) {
      setError(new Error("The two passwords do not match."));
      return;
    }
    setSaving(true);
    setError(null);
    const body = { ...form, supplier: form.role === "SUPPLIER" ? Number(form.supplier) || null : null };
    if (!body.password) delete body.password;
    try {
      const saved = await api(isNew ? "auth/users/" : `auth/users/${user.id}/`, { method: isNew ? "POST" : "PATCH", body });
      const label = ROLES.find((r) => r[0] === saved.role)?.[1];
      navigate("/admin/users", { state: { saved: isNew ? `Account ${saved.username} created as ${label}.` : `Changes to ${saved.username} saved.` } });
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="space-y-5">
        <Panel title="Account">
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <Field label="First name"><input className={inputClass} value={form.first_name} onChange={set("first_name")} autoFocus={isNew} /></Field>
              <Field label="Last name"><input className={inputClass} value={form.last_name} onChange={set("last_name")} /></Field>
            </div>
            <Field label="Username" hint={isNew ? "Used to sign in. Cannot be changed later." : "Cannot be changed"}>
              <input className={cx(inputClass, "font-mono")} value={form.username} onChange={set("username")} required disabled={!isNew}
                     autoComplete="off" />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Email"><input className={inputClass} type="email" value={form.email} onChange={set("email")} /></Field>
              <Field label="Phone" hint="For Critical alert SMS"><input className={inputClass} value={form.phone} onChange={set("phone")} /></Field>
            </div>
          </div>
        </Panel>
        <Panel title={isNew ? "Password" : "Reset password"}>
          <div className="space-y-4">
            {!isNew && <p className="text-sm text-muted">Leave both fields empty to keep the current password.</p>}
            <div className="grid grid-cols-2 gap-3">
              <Field label={isNew ? "Password" : "New password"} hint="At least 8 characters">
                <input className={inputClass} type="password" autoComplete="new-password" value={form.password}
                       onChange={set("password")} required={isNew} minLength={8} />
              </Field>
              <Field label="Repeat password">
                <input className={cx(inputClass, mismatch && "border-high")} type="password" autoComplete="new-password"
                       value={confirm} onChange={(e) => setConfirm(e.target.value)} required={isNew || Boolean(form.password)} />
              </Field>
            </div>
            {mismatch && <p className="text-xs font-medium text-high">The passwords do not match.</p>}
          </div>
        </Panel>
      </div>

      <div className="space-y-5">
        <Panel title="Role">
          <div className="space-y-2">
            {ROLES.map(([value, label, desc]) => (
              <label key={value}
                     className={cx("flex cursor-pointer items-start gap-3 rounded-2xl p-3 ring-1 transition-all",
                                   form.role === value ? "bg-accent-soft/60 ring-accent" : "ring-line hover:ring-ink/30",
                                   isSelf && "cursor-not-allowed opacity-70")}>
                <input type="radio" name="role" value={value} checked={form.role === value} onChange={set("role")}
                       disabled={isSelf} className="mt-1 accent-[var(--color-accent)]" />
                <span><span className="block text-sm font-semibold">{label}</span>
                  <span className="block text-xs text-muted">{desc}</span></span>
              </label>
            ))}
          </div>
          {isSelf && <p className="mt-3 text-xs text-muted">You cannot change your own role.</p>}
          {form.role === "SUPPLIER" && (
            <div className="mt-4">
              <Field label="Supplier company" hint="The account only sees this supplier's purchase orders.">
                <select className={inputClass} value={form.supplier} onChange={set("supplier")} required>
                  <option value="">Select a supplier…</option>
                  {(suppliers.data || []).map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}
                </select>
              </Field>
            </div>
          )}
        </Panel>
        <ErrorNote error={error} />
        <div className="flex gap-2">
          <Button variant="accent" disabled={saving || mismatch}>{saving ? "Saving…" : isNew ? "Create user" : "Save changes"}</Button>
          <Button type="button" variant="ghost" onClick={() => navigate("/admin/users")}>Cancel</Button>
        </div>
      </div>
    </form>
  );
}
