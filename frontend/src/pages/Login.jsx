import { ArrowRight, BrainCircuit, Gauge, Truck } from "lucide-react";
import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { ErrorNote, Field, inputClass } from "../components/ui";

const MODELS = [
  { code: "M1", label: "Demand forecast", icon: Gauge },
  { code: "M2", label: "Lead-time estimate", icon: Truck },
  { code: "M3", label: "Risk classification", icon: BrainCircuit },
];

export default function Login() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [form, setForm] = useState({ username: "", password: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={location.state?.from?.pathname || "/"} replace />;

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(form.username, form.password);
      navigate(location.state?.from?.pathname || "/", { replace: true });
    } catch (err) {
      setError(err.status === 401 ? new Error("Wrong username or password.") : err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen gap-3 p-3 md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div className="dots relative hidden overflow-hidden rounded-[32px] bg-chrome p-12 text-chrome-ink md:flex md:flex-col">
        <div className="pointer-events-none absolute -top-32 -right-24 size-96 rounded-full bg-accent/30 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-40 -left-24 size-96 rounded-full bg-low/20 blur-3xl" />

        <div className="relative inline-flex w-fit items-center gap-2 rounded-full bg-chrome-ink/10 px-3 py-1 text-xs font-semibold">
          <span className="size-1.5 animate-pulse rounded-full bg-accent" /> AI-driven logistics
        </div>
        <h1 className="relative mt-8 max-w-lg font-display text-6xl leading-[1.02] font-bold tracking-tight">
          Know what to order <span className="text-accent">before</span> the shelf runs empty.
        </h1>
        <p className="relative mt-5 max-w-md text-chrome-ink/65">
          Demand forecasts, supplier lead times and stockout risk in one place, with reorder recommendations for every product.
        </p>

        <div className="relative mt-auto grid grid-cols-3 gap-3">
          {MODELS.map(({ code, label, icon: Icon }, i) => (
            <div key={code} className="rise rounded-2xl bg-chrome-ink/8 p-4 ring-1 ring-chrome-ink/10 backdrop-blur"
                 style={{ animationDelay: `${200 + i * 120}ms` }}>
              <Icon className="size-5 text-accent" />
              <div className="mt-3 font-mono text-xs text-chrome-ink/50">{code}</div>
              <div className="text-sm font-semibold">{label}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="flex items-center justify-center px-4 py-12">
        <form onSubmit={submit} className="rise w-full max-w-sm">
          <div className="mb-10 flex items-center gap-3">
            <div className="grid size-11 place-items-center rounded-2xl bg-accent shadow-[0_8px_20px_-6px_var(--color-accent)]">
              <span className="size-4 rounded-full border-[3px] border-accent-ink" />
            </div>
            <div className="font-display text-2xl font-bold tracking-tight">LMAS</div>
          </div>
          <h2 className="font-display text-3xl font-bold tracking-tight">Welcome back</h2>
          <p className="mt-1 mb-8 text-muted">Sign in to the inventory control centre.</p>
          <div className="space-y-4">
            <Field label="Username">
              <input className={inputClass} autoFocus autoComplete="username" value={form.username}
                     onChange={(e) => setForm({ ...form, username: e.target.value })} required />
            </Field>
            <Field label="Password">
              <input className={inputClass} type="password" autoComplete="current-password" value={form.password}
                     onChange={(e) => setForm({ ...form, password: e.target.value })} required />
            </Field>
            <ErrorNote error={error} />
            <button disabled={busy}
                    className="group flex w-full items-center justify-between rounded-full bg-strong py-3 pr-2 pl-6 font-semibold text-strong-ink shadow-card transition-all hover:bg-accent active:scale-[0.98] disabled:opacity-60">
              {busy ? "Signing in…" : "Sign in"}
              <span className="grid size-9 place-items-center rounded-full bg-strong-ink/15 transition-transform group-hover:translate-x-0.5">
                <ArrowRight className="size-4" />
              </span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
